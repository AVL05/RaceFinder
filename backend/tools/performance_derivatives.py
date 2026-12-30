"""Compare encoding time and byte equivalence for existing image derivatives."""

import argparse
import io
import json
import statistics
import sys
import time
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def derivative_bytes(src, size, quality, *, optimized=False):
    """Measure the codec and resizing stages before any filesystem publication."""
    with Image.open(src) as image:
        if image.format == "JPEG":
            image.draft("RGB", (size, size))
        if optimized:
            ImageOps.exif_transpose(image, in_place=True)
        else:
            image = ImageOps.exif_transpose(image)
        image.thumbnail((size, size), Image.LANCZOS)
        if image.mode != "RGB" or not optimized:
            image = image.convert("RGB")
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


def main():
    from app.config import Settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--size", type=int, default=64)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    files = sorted(path for path in args.folder.rglob("*")
                   if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})
    if not 0 < args.size <= len(files) or args.repeat < 1:
        parser.error("sample size must fit the available image count and repetitions must be positive")
    sample = [files[i * len(files) // args.size] for i in range(args.size)]
    settings = Settings()
    rows = []
    for kind, size, quality in (("thumb", settings.thumb_size, 82), ("preview", settings.preview_size, 88)):
        for optimized in (False, True):
            derivative_bytes(sample[-1], size, quality, optimized=optimized)
        for repeat in range(args.repeat):
            times = {False: [], True: []}
            mismatches = 0
            for i, path in enumerate(sample):
                result = {}
                optimized_first = bool((i + repeat) % 2)
                for optimized in (optimized_first, not optimized_first):
                    start = time.perf_counter()
                    result[optimized] = derivative_bytes(path, size, quality, optimized=optimized)
                    times[optimized].append(time.perf_counter() - start)
                mismatches += result[True] != result[False]
            row = {"kind": kind, "repeat": repeat + 1, "photos": len(sample), "byte_mismatches": mismatches,
                   "legacy_mean_s": statistics.fmean(times[False]), "optimized_mean_s": statistics.fmean(times[True])}
            print(json.dumps(row), flush=True)
            rows.append(row)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    return int(any(row["byte_mismatches"] for row in rows))


if __name__ == "__main__":
    sys.exit(main())
