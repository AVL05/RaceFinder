"""Benchmark de extremo a extremo con una biblioteca SINTÉTICA y un servidor real.

Mide importación por carpeta, análisis OCR, búsqueda, RAM del proceso, VRAM del dispositivo NVIDIA y la
recuperación tras matar el servidor a medias. No mide precisión sobre fotos reales.
Requiere psutil (ver docs/PERFORMANCE-V2.md). Uso:
    python backend/tools/library_bench.py --photos 200 --device cuda [--v2] --out resultado.json
"""
import argparse
import json
import math
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from tools.synth import CONDS, generate  # noqa: E402


def make_library(folder: Path, n: int):
    """n archivos distintos a partir de unas decenas de imágenes: se añaden bytes al final del JPEG, que no
    cambian la imagen pero sí su hash y su tamaño."""
    base = folder.parent / "base"
    generate(base, max(1, min(5, math.ceil(n / len(CONDS)))), 1)
    originals = sorted(base.glob("*.jpg"))
    folder.mkdir()
    for i in range(n):
        data = originals[i % len(originals)].read_bytes()
        (folder / f"foto_{i:06d}.jpg").write_bytes(data + b"\0" * (i // len(originals)))


class Server:
    def __init__(self, data: Path, env: dict):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:get_app", "--factory", "--port", str(self.port),
             "--log-level", "error"], cwd=BACKEND, env={**os.environ, **env, "RACEFINDER_DATA": str(data)},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 120
        while True:
            try:
                self.health = self.call("/api/health")
                return
            except OSError:
                if self.proc.poll() is not None or time.time() > deadline:
                    raise RuntimeError("El servidor no ha arrancado")
                time.sleep(0.3)

    def call(self, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())

    def kill(self):
        self.proc.kill()
        self.proc.wait()


def vram_mib():
    try:
        out = subprocess.check_output(["nvidia-smi", "-i", "0", "--query-gpu=memory.used",
                                       "--format=csv,noheader,nounits"], text=True, timeout=3)
        return int(out.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def wait(server, done, peaks, timeout=3600):
    import psutil

    process = psutil.Process(server.proc.pid)
    deadline = time.time() + timeout
    while time.time() < deadline:
        # en Windows el python del entorno virtual lanza el intérprete real como proceso hijo
        rss = sum(p.memory_info().rss for p in [process, *process.children(recursive=True)]) / 2**20
        peaks["rss_mib"] = max(peaks.get("rss_mib", 0), rss)
        if (v := vram_mib()) is not None:
            peaks["vram_device_mib"] = max(peaks.get("vram_device_mib", 0), v)
        stats = server.call("/api/stats")
        if done(stats):
            return stats
        time.sleep(0.5)
    raise RuntimeError("Tiempo agotado")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--photos", type=int, default=200)
    ap.add_argument("--device", choices=("cpu", "cuda", "dml"), default="cpu")
    ap.add_argument("--v2", action="store_true")
    ap.add_argument("--searches", type=int, default=100)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    env = {"RACEFINDER_DEVICE": a.device, "RACEFINDER_FACE_DEVICE": a.device,
           "RACEFINDER_PERFORMANCE_V2": "1" if a.v2 else "0"}
    work = Path(tempfile.mkdtemp(prefix="rf-bench-"))
    server = None
    try:
        make_library(work / "photos", a.photos)
        peaks, report = {}, {"photos": a.photos, "requested_device": a.device, "performance_v2": a.v2,
                             "os": platform.platform(), "logical_cpus": os.cpu_count(), "vram_before_mib": vram_mib()}
        server = Server(work / "data", env)
        report["health"] = server.health
        start = time.perf_counter()
        server.call("/api/import/folder", {"path": str(work / "photos")})
        deadline = time.time() + 1800
        while server.call("/api/import/status")["running"]:
            if time.time() > deadline:
                raise RuntimeError("La importación no termina")
            time.sleep(0.2)
        report["import_s"] = round(time.perf_counter() - start, 2)

        # interrupción: se mata el servidor con el análisis a medias y se vuelve a abrir la misma biblioteca
        before = wait(server, lambda s: s["ocr"].get("done", 0) >= a.photos // 3, peaks)["ocr"]
        first_leg = time.perf_counter() - start
        server.kill()
        server = Server(work / "data", env)
        restart = time.perf_counter()
        after = wait(server, lambda s: not (s["ocr"].get("pending", 0) + s["ocr"].get("processing", 0)), peaks)
        second_leg = time.perf_counter() - restart
        report["recovery"] = {"done_before_kill": before.get("done", 0), "final": after["ocr"], "photos": after["photos"]}
        report["analysis_photos_per_s"] = round((a.photos - before.get("done", 0)) / second_leg, 3)
        report["import_and_first_third_s"] = round(first_leg, 2)

        numbers = [b["number"] for b in server.call("/api/bibs/index?limit=2000")["bibs"]] or ["1"]
        times = []
        for i in range(a.searches):
            t = time.perf_counter()
            server.call(f"/api/search?bib={numbers[i % len(numbers)]}&mode={'similar' if i % 2 else 'exact'}")
            times.append((time.perf_counter() - t) * 1000)
        report["search_ms"] = {"median": round(statistics.median(times), 1),
                               "p95": round(sorted(times)[math.ceil(0.95 * len(times)) - 1], 1)}
        report["peak"] = {k: round(v) for k, v in peaks.items()}
        text = json.dumps(report, indent=1)
        print(text)
        if a.out:
            a.out.write_text(text, encoding="utf-8")
    finally:
        if server:
            server.kill()
        for _ in range(20):
            shutil.rmtree(work, ignore_errors=True)
            if not work.exists():
                break
            time.sleep(0.5)


if __name__ == "__main__":
    main()
