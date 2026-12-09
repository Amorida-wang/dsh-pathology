"""Build data/manifest.json from the paired XY list (stdlib only)."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PAIRS = next(DATA.glob("*XY*.csv"), None) or next(DATA.glob("*.csv"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    rows = list(csv.DictReader(PAIRS.open(encoding="utf-8-sig")))
    samples = []
    problems = []
    for row in rows:
        image = row["X"].strip()
        mask = row["Y"].strip()
        image_path = DATA / image
        mask_path = DATA / mask
        if not image_path.is_file():
            problems.append(f"missing image: {image}")
            continue
        if not mask_path.is_file():
            problems.append(f"missing mask: {mask}")
            continue
        actual_image = sha256(image_path)
        actual_mask = sha256(mask_path)
        if row.get("X_sha256") and row["X_sha256"] != actual_image:
            problems.append(f"sha256 mismatch: {image}")
        if row.get("Y_sha256") and row["Y_sha256"] != actual_mask:
            problems.append(f"sha256 mismatch: {mask}")
        samples.append({
            "id": Path(image).stem,
            "image": image.replace("\\", "/"),
            "mask": mask.replace("\\", "/"),
            "width": int(row["width"]),
            "height": int(row["height"]),
            "split": row.get("split") or "test",
            "sha256": {"image": actual_image, "mask": actual_mask},
        })

    manifest = {
        "schemaVersion": "1.0",
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "dataset": "MoNuSeg (RationAI) 14 test pairs, binary union masks",
        "samples": samples,
    }
    out = DATA / "manifest.json"
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out} with {len(samples)} samples")
    for problem in problems:
        print("WARN", problem)


if __name__ == "__main__":
    main()