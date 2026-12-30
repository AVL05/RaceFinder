"""Probe shape-compatible detector batching and TensorRT on real OCR inputs."""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    import onnxruntime as ort
    from app.bibs import BibReader
    from app.device import resolve_ocr_device
    from app.performance import accelerator_error, detect_plan, open_ocr

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    files = sorted(p for p in args.folder.rglob("*") if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg"})
    if len(files) < 2:
        parser.error("two or more JPEGs are required")
    if resolve_ocr_device("cuda") != "cuda" or (plan := detect_plan("cuda")).device != "cuda":
        parser.error("CUDA with available VRAM is required")
    ocr = open_ocr(plan, strict=True)
    detector = ocr.text_det.infer
    tensors = {}
    pair = None

    class Capture:
        def __call__(self, tensor):
            nonlocal pair
            previous = tensors.get(tensor.shape)
            if previous is not None and pair is None:
                pair = previous, tensor.copy()
            elif pair is None:
                tensors[tensor.shape] = tensor.copy()
            return detector(tensor)

    reader = BibReader(ocr=ocr, plan=plan, optimized=True)
    ocr.text_det.infer = Capture()
    for index in range(min(16, len(files))):
        reader.read(files[index * len(files) // min(16, len(files))])
        if pair is not None:
            break
    report = {"onnxruntime": ort.__version__, "advertised_providers": ort.get_available_providers()}
    if pair is None:
        report["detector_batch"] = {"status": "blocked", "reason": "no equal detector input shapes"}
    else:
        packed = np.concatenate(pair, axis=0)

        def serial():
            return np.concatenate([detector(value)[0] for value in pair], axis=0)

        def batch():
            return detector(packed)[0]

        try:
            expected, actual = serial(), batch()
            metrics = {"status": "measured", "shape": list(packed.shape),
                       "exact": bool(np.array_equal(expected, actual)),
                       "max_absolute_delta": float(np.max(np.abs(expected - actual)))}
            elapsed = {"serial": [], "batch": []}
            for i in range(8):
                for name, run in (("serial", serial), ("batch", batch))[::1 if i % 2 == 0 else -1]:
                    begin = time.perf_counter()
                    run()
                    elapsed[name].append(time.perf_counter() - begin)
            metrics["median_seconds"] = {name: statistics.median(values) for name, values in elapsed.items()}
            report["detector_batch"] = metrics
        except Exception as error:  # noqa: BLE001 - record provider-specific runtime failures
            report["detector_batch"] = {"status": "failed", "error_type": type(error).__name__,
                                        "shape": list(packed.shape), "arena_mib": plan.arena_mib,
                                        "accelerator_failure": accelerator_error(error)}

    trt = "TensorrtExecutionProvider"
    if trt not in ort.get_available_providers():
        report["tensorrt"] = {"status": "blocked", "reason": "provider absent"}
    else:
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.enable_mem_pattern = False
        providers = [(trt, {"trt_max_workspace_size": str(256 * 2**20)}), "CPUExecutionProvider"]
        try:
            model = ort.InferenceSession(detector.path, options, providers=providers)
            active = model.get_providers()
            report["tensorrt"] = {"status": "initialized" if active[0] == trt else "blocked",
                                  "active_providers": active}
        except Exception as error:  # noqa: BLE001 - record missing provider dependencies as blocked
            report["tensorrt"] = {"status": "blocked", "error_type": type(error).__name__}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
