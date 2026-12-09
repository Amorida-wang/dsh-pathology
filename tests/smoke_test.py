"""Smoke test: manifest integrity and golden sample presence (stdlib only)."""

from __future__ import annotations

import csv
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
failures: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        failures.append(message)


def png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    check(head[:8] == b"\x89PNG\r\n\x1a\n", f"not a PNG: {path.name}")
    return struct.unpack(">II", head[16:24])


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    manifest_path = DATA / "manifest.json"
    check(manifest_path.is_file(), "data/manifest.json missing (run scripts/build_manifest.py)")
    if not manifest_path.is_file():
        return report()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    check(manifest.get("schemaVersion") == "1.0", "schemaVersion must be 1.0")
    samples = manifest.get("samples", [])
    check(len(samples) == 14, f"expected 14 samples, got {len(samples)}")

    ids = [s["id"] for s in samples]
    check(len(ids) == len(set(ids)), "duplicate sample ids")

    for sample in samples:
        image = DATA / sample["image"]
        mask = DATA / sample["mask"]
        check(image.is_file(), f"missing image: {sample['image']}")
        check(mask.is_file(), f"missing mask: {sample['mask']}")
        if not (image.is_file() and mask.is_file()):
            continue
        width, height = png_size(image)
        mask_w, mask_h = png_size(mask)
        check((width, height) == (sample["width"], sample["height"]),
              f"size mismatch for {sample['id']}")
        check((width, height) == (mask_w, mask_h),
              f"image/mask size mismatch for {sample['id']}")
        check(sha256(image) == sample["sha256"]["image"], f"image sha256 mismatch: {sample['id']}")
        check(sha256(mask) == sample["sha256"]["mask"], f"mask sha256 mismatch: {sample['id']}")

    pairs = next(DATA.glob("*XY*.csv"), None)
    if pairs:
        rows = list(csv.DictReader(pairs.open(encoding="utf-8-sig")))
        check(len(rows) == len(samples), "sample count differs from XY pairing list")
        by_image = {s["image"]: s for s in samples}
        for row in rows:
            key = row["X"].replace("\\", "/")
            check(key in by_image, f"pairing row not in manifest: {key}")
            if key in by_image:
                check(by_image[key]["mask"] == row["Y"].replace("\\", "/"),
                      f"mask path mismatch: {key}")

    golden = json.loads((DATA / "samples.golden.json").read_text(encoding="utf-8"))
    for sample_id in golden.get("ids", []):
        check(sample_id in ids, f"golden id not in manifest: {sample_id}")

    return report()


def report() -> int:
    if failures:
        print(f"FAIL ({len(failures)} problems)")
        for item in failures:
            print(" -", item)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())