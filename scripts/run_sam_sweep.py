"""SAM prompt-density sweep on one sample (experiment 3).

Varies only ``minDistance`` (the minimum distance between hematoxylin peaks),
keeping peakThreshold/minArea/maxArea fixed, and records how the prompt count
and the foreground-level metrics move.

Usage:
    .venv-stardist\\Scripts\\python.exe scripts/run_sam_sweep.py \
        --sample TCGA-2Z-A9J9-01A-01-TS1 --distances 3,5,7,10,14 \
        --out runs/sam-sweep/analysis-1
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "pathology_tools"
DATA = ROOT / "data"

if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def run_tool(name: str, argv: list) -> tuple[int, float]:
    module = importlib.import_module(name)
    saved = sys.argv
    sys.argv = [f"{name}.py", *argv]
    started = time.perf_counter()
    try:
        module.main()
        code = 0
    except SystemExit as exc:
        code = int(exc.code or 0)
    finally:
        sys.argv = saved
    return code, time.perf_counter() - started


def pearson(xs: list, ys: list) -> float | None:
    if len(xs) < 3:
        return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    return round(num / den, 4) if den else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", default="TCGA-2Z-A9J9-01A-01-TS1")
    parser.add_argument("--distances", default="3,5,7,10,14")
    parser.add_argument("--out", default="runs/sam-sweep/analysis-1")
    args = parser.parse_args()

    out_root = (ROOT / args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    sample = next(item for item in load_json(DATA / "manifest.json")["samples"]
                  if item["id"] == args.sample)
    mask = DATA / sample["mask"]
    distances = [int(d.strip()) for d in args.distances.split(",") if d.strip()]

    rows = []
    for distance in distances:
        base = out_root / f"d{distance}"
        seg_dir = base / "segment"
        code, seconds = run_tool("segment", [
            "--input", sample["id"], "--out-dir", str(seg_dir),
            "--params", "method=sam", "--params", f"minDistance={distance}",
        ])
        if code != 0:
            rows.append({"minDistance": distance, "ok": False})
            print(f"[sweep] minDistance={distance}: FAILED (exit {code})", flush=True)
            continue

        eval_dir = base / "evaluate"
        run_tool("evaluate", [
            "--input", str(seg_dir / "artifacts" / "binary.png"),
            "--mask", str(mask), "--out-dir", str(eval_dir),
        ])

        seg_metrics = load_json(seg_dir / "result.json").get("metrics") or {}
        eval_metrics = load_json(eval_dir / "result.json").get("metrics") or {}
        row = {
            "minDistance": distance,
            "ok": True,
            "prompts": seg_metrics.get("promptCount"),
            "nucleiCount": seg_metrics.get("nucleiCount"),
            "foregroundRatio": seg_metrics.get("foregroundRatio"),
            "dice": eval_metrics.get("dice"),
            "iou": eval_metrics.get("iou"),
            "precision": eval_metrics.get("precision"),
            "recall": eval_metrics.get("recall"),
            "seconds": round(seconds, 2),
        }
        rows.append(row)
        print(f"[sweep] minDistance={distance}: prompts={row['prompts']} "
              f"dice={row['dice']} precision={row['precision']} "
              f"recall={row['recall']} ({row['seconds']}s)", flush=True)

    good = [r for r in rows if r.get("ok")]
    lines = [
        "| minDistance | 提示点数 | 核数 | Dice | IoU | Precision | Recall | 耗时(s) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in good:
        lines.append(
            f"| {r['minDistance']} | {r['prompts']} | {r['nucleiCount']} | "
            f"{r['dice']:.4f} | {r['iou']:.4f} | {r['precision']:.4f} | "
            f"{r['recall']:.4f} | {r['seconds']:.1f} |")
    table = "\n".join(lines) + "\n"

    correlations = {}
    for key in ("dice", "precision", "recall"):
        correlations[key] = pearson([r["prompts"] for r in good],
                                    [r[key] for r in good])

    payload = {
        "schemaVersion": "1.0",
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "sample": sample["id"],
        "varied": "minDistance",
        "rows": rows,
        "pearson_prompts_vs": correlations,
    }
    (out_root / "sweep.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_root / "sweep.md").write_text(
        f"# SAM minDistance 敏感性实验（{sample['id']}）\n\n{table}\n"
        f"提示点数与各指标的 Pearson r：{json.dumps(correlations, ensure_ascii=False)}\n",
        encoding="utf-8")
    print("\n" + table, flush=True)
    print("Pearson r (prompts vs):", json.dumps(correlations, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
