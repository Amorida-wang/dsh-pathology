"""Dataset overview: per-sample and aggregate foreground statistics.

Writes ``data/dataset-stats.json`` next to the manifest. Requires Pillow.

Usage:
    python scripts/dataset_stats.py
"""

from __future__ import annotations

import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def main() -> None:
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    rows = []
    for sample in manifest["samples"]:
        mask = Image.open(DATA / sample["mask"]).convert("L")
        histogram = mask.histogram()
        total = sample["width"] * sample["height"]
        foreground = sum(histogram[128:])
        rows.append({
            "id": sample["id"],
            "width": sample["width"],
            "height": sample["height"],
            "foregroundPixels": foreground,
            "foregroundRatio": round(foreground / total, 6),
            "distinctValues": [value for value, count in enumerate(histogram) if count][:8],
        })

    ratios = [row["foregroundRatio"] for row in rows]
    summary = {
        "schemaVersion": "1.0",
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "sampleCount": len(rows),
        "totalForegroundPixels": sum(row["foregroundPixels"] for row in rows),
        "foregroundRatio": {
            "mean": round(statistics.fmean(ratios), 6),
            "min": min(ratios),
            "max": max(ratios),
            "stdev": round(statistics.pstdev(ratios), 6) if len(ratios) > 1 else 0.0,
        },
        "samples": rows,
    }
    target = DATA / "dataset-stats.json"
    target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {target}: {len(rows)} samples, mean foreground {summary['foregroundRatio']['mean']:.4f}")


if __name__ == "__main__":
    main()