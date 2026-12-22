"""Run every method on every manifest sample, in one process.

Model caches live at module level in the backends, so looping here loads
StarDist / SAM / Cellpose models only once for the whole sweep.

Writes:
    runs/benchmark/analysis-1/<sample>/<method>/{segment,evaluate,measure}/
    runs/benchmark/analysis-1/benchmark.json   per-sample rows + aggregates
    runs/benchmark/analysis-1/benchmark.md     the summary table

Usage:
    .venv-stardist\\Scripts\\python.exe scripts/run_benchmark.py \
        --out runs/benchmark/analysis-1
"""

from __future__ import annotations

import argparse
import importlib
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "pathology_tools"
DATA = ROOT / "data"

if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

METHODS = ("stardist", "sam", "cellpose")
METRIC_KEYS = ("dice", "iou", "precision", "recall", "nucleiCount", "foregroundRatio", "areaMean")


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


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


def run_method(sample: dict, method: str, out_root: Path) -> dict:
    sid = sample["id"]
    mask = DATA / sample["mask"]
    base = out_root / sid / method
    seg_dir = base / "segment"
    row = {"sample": sid, "method": method, "ok": False, "error": None}

    code, seconds = run_tool("segment", [
        "--input", sid, "--out-dir", str(seg_dir),
        "--params", f"method={method}",
        "--params", "probThreshold=0.69",
        "--params", "nmsThreshold=0.3",
    ])
    if code != 0:
        row["error"] = f"segment exit {code}"
        row["seconds"] = round(seconds, 2)
        return row

    eval_dir = base / "evaluate"
    run_tool("evaluate", [
        "--input", str(seg_dir / "artifacts" / "binary.png"),
        "--mask", str(mask), "--out-dir", str(eval_dir),
    ])
    measure_dir = base / "measure"
    run_tool("measure", [
        "--input", str(seg_dir / "artifacts" / "instances.png"),
        "--out-dir", str(measure_dir),
    ])

    metrics = {}
    for dirname in ("segment", "evaluate", "measure"):
        metrics.update(load_json(base / dirname / "result.json").get("metrics") or {})
    for key in METRIC_KEYS:
        row[key] = metrics.get(key)
    row["ok"] = True
    row["seconds"] = round(seconds, 2)
    return row


def summarize(rows: list) -> dict:
    summary: dict = {}
    for method in METHODS:
        mine = [r for r in rows if r["method"] == method and r["ok"]]
        if not mine:
            continue
        entry = {"n": len(mine)}
        for key in ("dice", "iou", "precision", "recall", "nucleiCount", "foregroundRatio", "areaMean"):
            values = [r[key] for r in mine if isinstance(r.get(key), (int, float))]
            if values:
                entry[key] = {
                    "mean": round(statistics.fmean(values), 6),
                    "std": round(statistics.stdev(values), 6) if len(values) > 1 else 0.0,
                    "min": round(min(values), 6),
                    "max": round(max(values), 6),
                }
        seconds = [r["seconds"] for r in mine if isinstance(r.get("seconds"), (int, float))]
        if seconds:
            entry["seconds"] = {
                "mean": round(statistics.fmean(seconds), 2),
                "std": round(statistics.stdev(seconds), 2) if len(seconds) > 1 else 0.0,
            }
        summary[method] = entry
    return summary


def to_markdown(summary: dict) -> str:
    lines = [
        "| 方法 | Dice (mean±std) | IoU (mean±std) | Precision | Recall | 核数 | 平均耗时(s) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        entry = summary.get(method)
        if not entry:
            lines.append(f"| {method} | — | — | — | — | — | — |")
            continue
        def cell(key: str) -> str:
            value = entry.get(key)
            return "—" if not value else (f"{value['mean']:.4f}±{value['std']:.4f}"
                                         if value["std"] else f"{value['mean']:.4f}")
        sec = entry.get("seconds") or {}
        lines.append(
            f"| {method} | {cell('dice')} | {cell('iou')} | {cell('precision')} | "
            f"{cell('recall')} | {cell('nucleiCount')} | "
            f"{(sec.get('mean', 0.0)):.1f} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="runs/benchmark/analysis-1")
    parser.add_argument("--methods", default=",".join(METHODS))
    parser.add_argument("--samples", default="", help="comma separated sample ids")
    args = parser.parse_args()

    out_root = (ROOT / args.out).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    methods = [m.strip() for m in args.methods.split(",") if m.strip()]
    manifest = load_json(DATA / "manifest.json")
    samples = manifest.get("samples", [])
    wanted = [s.strip() for s in args.samples.split(",") if s.strip()]
    if wanted:
        samples = [s for s in samples if s["id"] in wanted]

    rows: list = []
    started_at = now()
    print(f"[bench] {len(samples)} samples x {len(methods)} methods -> {out_root}", flush=True)
    for index, sample in enumerate(samples, 1):
        for method in methods:
            row = run_method(sample, method, out_root)
            rows.append(row)
            if row["ok"]:
                print(f"[bench] {index}/{len(samples)} {sample['id']} {method}: "
                      f"dice={row.get('dice')} iou={row.get('iou')} "
                      f"n={row.get('nucleiCount')} {row['seconds']}s", flush=True)
            else:
                print(f"[bench] {index}/{len(samples)} {sample['id']} {method}: FAILED "
                      f"{row['error']}", flush=True)

    summary = summarize(rows)
    payload = {
        "schemaVersion": "1.0",
        "startedAt": started_at,
        "finishedAt": now(),
        "methods": methods,
        "samples": [s["id"] for s in samples],
        "rows": rows,
        "summary": summary,
    }
    (out_root / "benchmark.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    table = to_markdown(summary)
    (out_root / "benchmark.md").write_text(
        f"# 全测试集对比（{len(samples)} 样本）\n\n{table}", encoding="utf-8")
    print("\n" + table, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
