"""Reproduce the Python OCR comparison on a read-only photo corpus."""

import argparse
import hashlib
import json
import math
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack
from itertools import islice
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
PROFILES = ("legacy", "reference", "v2", "adaptive", "lut", "lut-cv1", "fast-resize", "io-binding", "batch12")


def summary(values):
    if not values:
        return None
    data = sorted(values)
    return {"mean": statistics.fmean(data), "max": data[-1],
            "p95": data[math.ceil(0.95 * len(data)) - 1], "p99": data[math.ceil(0.99 * len(data)) - 1],
            "n": len(data)}


def ordered_results(files, fn, workers):
    """Keep admission bounded while retaining deterministic photo order in the report."""
    jobs = iter(enumerate(files))
    result = [None] * len(files)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        def submit(job):
            index, file = job
            return pool.submit(fn, file), index

        pending = dict(submit(job) for job in islice(jobs, workers))
        done_count = 0
        while pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                result[pending.pop(future)] = future.result()
                done_count += 1
                if done_count % 100 == 0:
                    print(f"  {done_count}/{len(files)}", file=sys.stderr, flush=True)
                job = next(jobs, None)
                if job is not None:
                    item, index = submit(job)
                    pending[item] = index
    return result


def gpu_sample():
    if not shutil.which("nvidia-smi"):
        return None
    try:
        text = subprocess.check_output(
            ["nvidia-smi", "-i", "0", "--query-gpu=memory.used,utilization.gpu",
             "--format=csv,noheader,nounits"], text=True, timeout=3, stderr=subprocess.DEVNULL,
        )
        return tuple(map(int, text.strip().split(",")))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def compare(reference, candidate):
    counts = {"numbers": 0, "boxes_and_text": 0, "exact": 0}

    def key(detection):
        return detection["number"], detection["raw_text"], detection["bbox"]

    for left, right in zip(reference, candidate, strict=True):
        counts["numbers"] += {d["number"] for d in left} == {d["number"] for d in right}
        counts["boxes_and_text"] += sorted(map(key, left)) == sorted(map(key, right))
        counts["exact"] += left == right
    return counts


def child(manifest, destination):
    import cv2
    import numpy as np
    import onnxruntime as ort
    import psutil
    from app import bibs, resize
    from app.device import resolve_ocr_device
    from app.evaluation import compute_metrics
    from app.performance import (
        PROVIDERS,
        STAGES,
        ResourcePlan,
        StageSession,
        detect_plan,
        open_ocr,
    )

    class BoundIO(StageSession):
        def _infer(self, array):
            array = np.ascontiguousarray(array)
            binding = self.session.io_binding()
            binding.bind_cpu_input(self.input_name, array)
            for name in self.output_names:
                binding.bind_output(name, "cpu")
            self.session.run_with_iobinding(binding)
            return binding.copy_outputs_to_cpu()

    job = json.loads(manifest.read_text(encoding="utf-8"))
    profile, device = job["profile"], job["device"]
    if profile == "lut-cv1":
        cv2.setNumThreads(1)
    if resolve_ocr_device(device) != device:
        raise RuntimeError(f"Requested provider {device} unavailable")
    detected = detect_plan(device)
    if profile != "legacy" and detected.device != device:
        raise RuntimeError(f"Insufficient telemetry or free memory for {device}")
    arena = job.get("arena_mib") or detected.arena_mib
    if profile != "legacy" and arena > detected.arena_mib:
        raise RuntimeError(f"Requested {arena} MiB per model exceeds current CUDA headroom")
    workers = detected.workers if profile == "adaptive" else job["workers"] or detected.workers
    plan = ResourcePlan(device, workers, job["threads"] or detected.threads, arena)
    ram_before = psutil.virtual_memory().available / 2**20
    gpu_before = gpu_sample() if device != "cpu" else None
    resize.set_fast(profile == "fast-resize")
    start = time.perf_counter()
    if profile == "legacy":
        reader = bibs.BibReader(device=device, optimized=False)
    else:
        model = open_ocr(plan, strict=True, session_type=BoundIO if profile == "io-binding" else StageSession,
                         lut=profile in ("lut", "lut-cv1"))
        reader = bibs.BibReader(ocr=model, plan=plan, optimized=profile != "reference")
    pipeline = reader.ocr
    if profile == "batch12":
        pipeline.text_rec.rec_batch_num = 12

    def check_providers():
        active = [getattr(getattr(pipeline, component), attr).session.get_providers()
                  for component, attr in STAGES]
        if any(providers[0] != PROVIDERS[device] for providers in active):
            raise RuntimeError(f"Benchmark changed provider: {active}")
        return active

    active = check_providers()
    model_hashes = {}
    for component, attr in STAGES:
        adapter = getattr(getattr(pipeline, component), attr)
        path = adapter.path if isinstance(adapter, StageSession) else adapter.session._model_path
        with Path(path).open("rb") as stream:
            model_hashes[component] = hashlib.file_digest(stream, "sha256").hexdigest()
    ready = time.perf_counter()
    warm = [Path(p) for p in job["warm"]]
    ordered_results(warm, reader.read, workers)
    warmed = time.perf_counter()
    phases = defaultdict(list)
    input_shapes = defaultdict(list)

    def instrument(name, fn):
        def timed(*args, **kwargs):
            begin = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                phases[name].append(time.perf_counter() - begin)
        return timed

    class TimedSession:
        def __init__(self, name, inner):
            self.name = name
            self.session = inner.session
            self.call = instrument(name, inner)

        def __call__(self, array):
            input_shapes[self.name].append(array.shape)
            return self.call(array)

    def analyze(file):
        begin = time.perf_counter()
        detections = [d.dict() for d in reader.read(file)]
        return detections, time.perf_counter() - begin

    stop = threading.Event()
    rss, cpu, vram, gpu = [], [], [], []
    proc = psutil.Process()

    def sample():
        proc.cpu_percent()
        while not stop.is_set():
            rss.append(proc.memory_info().rss / 2**20)
            cpu.append(proc.cpu_percent() / (psutil.cpu_count() or 1))
            if device != "cpu" and (values := gpu_sample()):
                vram.append(values[0])
                gpu.append(values[1])
            stop.wait(0.5)

    sampler = threading.Thread(target=sample, daemon=True)
    with ExitStack() as patches:
        patches.enter_context(patch.object(bibs.ImageOps, "exif_transpose",
                                          instrument("decode_exif", bibs.ImageOps.exif_transpose)))
        patches.enter_context(patch.object(bibs, "resize_rgb", instrument("resize", bibs.resize_rgb)))
        for component, attr in STAGES:
            stage = getattr(pipeline, component)
            patches.enter_context(patch.object(stage, attr, TimedSession(component, getattr(stage, attr))))
        begin = time.perf_counter()
        sampler.start()
        try:
            rows = ordered_results(job["photos"], analyze, workers)
        finally:
            duration = time.perf_counter() - begin
            stop.set()
            sampler.join()
    check_providers()
    expected = [{"id": i, "truth": set(label["bibs"]), "pred": {d["number"] for d in rows[i][0]},
                 "tags": label.get("tags", []), "seconds": rows[i][1]}
                for i, label in enumerate(job["labels"]) if label is not None]
    accuracy = compute_metrics(expected) if expected else None
    if accuracy:
        accuracy.pop("errors", None)
    report = {"profile": profile, "device": device, "providers": active, "onnxruntime": ort.__version__,
              "workers": workers, "opencv_threads": cv2.getNumThreads(),
              "ort_threads": plan.threads if profile != "legacy" else None,
              "arena_mib_per_model": plan.arena_mib if profile != "legacy" else None,
              "host_available_ram_before_mib": ram_before, "gpu_before_mib_and_pct": gpu_before,
              "startup_s": ready - start, "warmup_s": warmed - ready, "photos": len(rows),
              "photos_per_s": len(rows) / duration, "total_s": duration, "latency_s": summary([r[1] for r in rows]),
              "stage_s": {name: summary(values) for name, values in phases.items()}, "rss_mib": summary(rss),
              "input_shapes": {name: [[list(shape), count] for shape, count in Counter(shapes).most_common()]
                               for name, shapes in input_shapes.items()},
              "cpu_machine_pct": summary(cpu[1:]), "vram_device_mib": summary(vram), "gpu_device_pct": summary(gpu),
              "model_sha256": model_hashes, "accuracy": accuracy, "detections": [r[0] for r in rows]}
    destination.write_text(json.dumps(report), encoding="utf-8")


def main():
    import psutil
    from app.evaluation import split_for

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--profiles", nargs="+", choices=PROFILES, default=["reference", "v2"])
    parser.add_argument("--device", choices=("cpu", "cuda", "dml"), default="cuda")
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--workers", type=int, default=3, help="0 selects hardware policy")
    parser.add_argument("--threads", type=int, default=2, help="0 selects hardware policy")
    parser.add_argument("--arena-mib", type=int, help="fix the CUDA arena budget per model for all repetitions")
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--split", choices=("tune", "test"))
    args = parser.parse_args()
    if not (args.folder.is_dir() and args.size > 0 and args.warmup > 0 and args.repeat > 0
            and 0 <= args.workers <= 16 and 0 <= args.threads <= 32):
        parser.error("invalid folder, sample size, warm-up, concurrency or repetition count")
    if args.split and not args.labels:
        parser.error("--split requires --labels")
    if "io-binding" in args.profiles and args.device != "cuda":
        parser.error("the I/O Binding probe requires CUDA")
    if args.arena_mib is not None and (args.device != "cuda" or not 128 <= args.arena_mib <= 768):
        parser.error("--arena-mib requires CUDA and a budget of 128–768 MiB")
    folder = args.folder.resolve()
    all_files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in EXTENSIONS)
    labels = json.loads(args.labels.read_text(encoding="utf-8-sig")) if args.labels else {}
    if args.labels:
        labeled = []
        for path in all_files:
            if path.relative_to(folder).as_posix() not in labels:
                continue
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if args.split is None or split_for(digest) == args.split:
                labeled.append(path)
        all_files = labeled
    if len(all_files) < args.size:
        parser.error(f"requested {args.size} photos, only {len(all_files)} available")
    files = [all_files[i * len(all_files) // args.size] for i in range(args.size)]
    selected = set(files)
    warm = [p for p in reversed(all_files) if p not in selected][:args.warmup]
    if len(warm) < args.warmup:
        warm.extend(files[:args.warmup - len(warm)])
    names = [p.relative_to(folder).as_posix() for p in files]
    report = {"os": platform.platform(), "logical_cpus": psutil.cpu_count(),
              "physical_cores": psutil.cpu_count(logical=False), "ram_mib": psutil.virtual_memory().total / 2**20,
              "sample_sha256": hashlib.sha256("\n".join(names).encode()).hexdigest(),
              "warmup_photos": len(warm), "split": args.split, "runs": []}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    controls = None
    control_models = None
    reference = args.profiles[0]
    with tempfile.TemporaryDirectory(prefix="racefinder-performance-") as work:
        manifest, destination = Path(work) / "manifest.json", Path(work) / "result.json"
        for repeat in range(args.repeat):
            shift = repeat % len(args.profiles)
            profiles = args.profiles[shift:] + args.profiles[:shift]
            for profile in profiles:
                print(f"{profile} {args.device} n={args.size} repeat={repeat + 1}", flush=True)
                job = {"profile": profile, "device": args.device, "workers": args.workers, "threads": args.threads,
                       "arena_mib": args.arena_mib,
                       "photos": [str(p) for p in files], "warm": [str(p) for p in warm],
                       "labels": [labels.get(name) for name in names]}
                manifest.write_text(json.dumps(job), encoding="utf-8")
                code = subprocess.run([sys.executable, __file__, "--child", str(manifest), str(destination)],
                                      check=False).returncode
                if code:
                    result = {"profile": profile, "device": args.device, "photos": args.size,
                              "status": "failed", "exit_code": code}
                else:
                    result = json.loads(destination.read_text(encoding="utf-8"))
                    detections = result.pop("detections")
                    if controls is None and profile == reference:
                        controls, control_models = detections, result["model_sha256"]
                    if controls is not None:
                        if result["model_sha256"] != control_models:
                            raise RuntimeError("model hashes differ")
                        result["equivalence"] = compare(controls, detections)
                    result["status"] = "measured"
                    print(f"  {result['photos_per_s']:.3f} photos/s", flush=True)
                report["runs"].append({**result, "repeat": repeat + 1})
                args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return int(any(run["status"] != "measured" for run in report["runs"]))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        sys.exit(main())
