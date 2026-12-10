"""Run the whole analysis in one interpreter, one process.

Same tool scripts, same ``result.json`` layout, but the five steps are imported
and executed in-process instead of five separate Python starts. Measured effect:
~35 s of repeated interpreter/TF import becomes one import.

Usage:
    .venv-stardist\\Scripts\\python.exe scripts\\run_analysis.py \
        --input TCGA-2Z-A9J9-01A-01-TS1 --out-dir runs/s-xxx/analysis-1
"""

from __future__ import annotations

import argparse
import importlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "pathology_tools"
DATA = ROOT / "data"

if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def sample(sample_id: str) -> dict:
    manifest = load_json(DATA / "manifest.json")
    for item in manifest.get("samples", []):
        if item["id"] == sample_id:
            return item
    raise SystemExit(f"unknown sample: {sample_id}")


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


STATUS_FILE = "run-status.json"


def write_status(out: Path, **payload) -> None:
    try:
        out.mkdir(parents=True, exist_ok=True)
        (out / STATUS_FILE).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:  # noqa: BLE001 - status file is best-effort
        pass


def start_detached(out: Path) -> int:
    """Spawn the same command in a detached process so a shell timeout cannot kill it."""
    log = out / "run.log"
    argv = [item for item in sys.argv[1:] if item not in ("--detach",)]
    cmd = [sys.executable, str(Path(__file__).resolve()), *argv]
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    with log.open("ab") as handle:
        subprocess.Popen(cmd, cwd=str(ROOT), stdout=handle, stderr=subprocess.STDOUT,
                         creationflags=flags, close_fds=True)
    write_status(out, status="running", startedAt=now(), pid="detached")
    print(json.dumps({"detached": True, "outDir": str(out), "log": str(log)}, ensure_ascii=False))
    return 0


def wait_for(out: Path, timeout: int) -> int:
    """Poll the status file; exit 2 when the worker is still running."""
    deadline = time.time() + max(10, timeout)
    last_steps: list = []
    while time.time() < deadline:
        status = json.loads((out / STATUS_FILE).read_text(encoding="utf-8")) if (out / STATUS_FILE).is_file() else {}
        state = status.get("status")
        if state in ("completed", "failed"):
            print(json.dumps(status, ensure_ascii=False))
            return 0 if state == "completed" else 1
        steps = status.get("steps") or []
        if steps and steps != last_steps:
            for step in steps:
                print(f"[wait] {step.get('tool')}: {step.get('seconds')}s", flush=True)
            last_steps = steps
        time.sleep(2)
    print(json.dumps({"stillRunning": True, "outDir": str(out)}, ensure_ascii=False))
    return 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="sample id or image path (not needed with --wait)")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--method", default="stardist")
    parser.add_argument("--prob-threshold", default="0.69")
    parser.add_argument("--nms-threshold", default="0.3")
    parser.add_argument("--skip-evaluate", action="store_true")
    parser.add_argument("--methods", help="comma separated, e.g. stardist,sam (comparison mode)")
    parser.add_argument("--detach", action="store_true", help="start the run in a detached process and exit")
    parser.add_argument("--wait", action="store_true", help="poll --out-dir/run-status.json and report progress")
    parser.add_argument("--wait-timeout", type=int, default=120)
    args = parser.parse_args()

    out = Path(args.out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    if not args.wait and not args.input:
        parser.error("--input is required unless --wait is used")

    if args.wait:
        return wait_for(out, args.wait_timeout)
    if args.detach:
        return start_detached(out)
    meta = sample(args.input) if "/" not in args.input and "\\" not in args.input else None
    mask = str(DATA / meta["mask"]) if meta else None
    started_at = now()
    t0 = time.perf_counter()
    steps = []

    def record(name: str, code: int, duration: float) -> None:
        steps.append({"tool": name, "code": code, "seconds": round(duration, 2)})
        print(f"[run_analysis] {name}: exit={code} {duration:.1f}s", flush=True)
        write_status(out, status="running", startedAt=started_at, steps=steps)

    methods = [m.strip() for m in (args.methods or "").split(",") if m.strip()]
    if methods:
        return run_multi(out, args, methods, mask, steps, record, started_at)

    code, dur = run_tool("segment", [
        "--input", args.input, "--out-dir", str(out / "segment"),
        "--params", f"method={args.method}",
        "--params", f"probThreshold={args.prob_threshold}",
        "--params", f"nmsThreshold={args.nms_threshold}",
    ])
    record("segment", code, dur)
    if code != 0:
        return finish(out, steps, started_at, code)

    instances = out / "segment" / "artifacts" / "instances.png"
    binary = out / "segment" / "artifacts" / "binary.png"

    if mask and not args.skip_evaluate:
        code, dur = run_tool("evaluate", [
            "--input", str(binary), "--mask", mask, "--out-dir", str(out / "evaluate")])
        record("evaluate", code, dur)

    if mask:
        code, dur = run_tool("qc", [
            "--input", str(instances), "--mask", mask, "--out-dir", str(out / "qc")])
        record("qc", code, dur)

    code, dur = run_tool("measure", [
        "--input", str(instances), "--out-dir", str(out / "measure")])
    record("measure", code, dur)

    code, dur = run_tool("report", [
        "--input", str(out), "--out-dir", str(out / "report")])
    record("report", code, dur)

    return finish(out, steps, started_at, 0)


def run_multi(out: Path, args, methods: list, mask, steps: list, record, started_at: str) -> int:
    """Run each method into its own sub-directory and build a comparison report."""
    results: dict = {}
    for method in methods:
        seg_dir = out / f"segment-{method}"
        code, dur = run_tool("segment", [
            "--input", args.input, "--out-dir", str(seg_dir),
            "--params", f"method={method}",
            "--params", f"probThreshold={args.prob_threshold}",
            "--params", f"nmsThreshold={args.nms_threshold}",
        ])
        record(f"segment[{method}]", code, dur)
        if code != 0:
            return finish(out, steps, started_at, code)

        binary = seg_dir / "artifacts" / "binary.png"
        instances = seg_dir / "artifacts" / "instances.png"
        results[method] = {"segment": seg_dir / "result.json"}

        if mask and not args.skip_evaluate:
            eval_dir = out / f"evaluate-{method}"
            code, dur = run_tool("evaluate", [
                "--input", str(binary), "--mask", mask, "--out-dir", str(eval_dir)])
            record(f"evaluate[{method}]", code, dur)
            results[method]["evaluate"] = eval_dir / "result.json"

        measure_dir = out / f"measure-{method}"
        code, dur = run_tool("measure", [
            "--input", str(instances), "--out-dir", str(measure_dir)])
        record(f"measure[{method}]", code, dur)
        results[method]["measure"] = measure_dir / "result.json"

    first = methods[0]
    instances = out / f"segment-{first}" / "artifacts" / "instances.png"
    if mask and instances.is_file():
        code, dur = run_tool("qc", [
            "--input", str(instances), "--mask", mask, "--out-dir", str(out / "qc")])
        record("qc", code, dur)

    params: list = []
    def add(name: str, path) -> None:
        if path and Path(path).is_file():
            params.extend(["--params", f"{name}={path}"])

    if "stardist" in results:
        add("sotaResult", results["stardist"]["segment"])
        add("evalSota", results["stardist"].get("evaluate"))
        add("measureSota", results["stardist"].get("measure"))
    if "sam" in results:
        add("ourResult", results["sam"]["segment"])
        add("evalOur", results["sam"].get("evaluate"))
        add("measureOur", results["sam"].get("measure"))
    if "cellpose" in results:
        params.extend(["--params", "thirdName=Cellpose"])
        add("thirdResult", results["cellpose"]["segment"])
        add("evalThird", results["cellpose"].get("evaluate"))
        add("measureThird", results["cellpose"].get("measure"))

    code, dur = run_tool("report", [
        "--input", str(out), "--out-dir", str(out / "report"), *params])
    record("report", code, dur)
    return finish(out, steps, started_at, code)

def collect_summary(out: Path) -> dict:
    """Metrics for both layouts: single ``segment/`` or comparison ``segment-*/``."""
    result: dict = {}

    def read(path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    segments = sorted(out.glob("segment-*/result.json"))
    if segments:
        methods = {}
        for seg_path in segments:
            name = seg_path.parent.name[len("segment-"):]
            seg = read(seg_path).get("metrics") or {}
            ev = read(out / f"evaluate-{name}" / "result.json").get("metrics") or {}
            methods[name] = {
                "nucleiCount": seg.get("nucleiCount"),
                "foregroundRatio": seg.get("foregroundRatio"),
                "dice": ev.get("dice"),
                "iou": ev.get("iou"),
                "precision": ev.get("precision"),
                "recall": ev.get("recall"),
            }
        result["methods"] = methods
        primary = methods.get("stardist") or next(iter(methods.values()))
        result.update({key: value for key, value in primary.items() if value is not None})
    else:
        seg = read(out / "segment" / "result.json").get("metrics") or {}
        ev = read(out / "evaluate" / "result.json").get("metrics") or {}
        for key, value in {**seg, **ev}.items():
            if key in ("dice", "iou", "precision", "recall", "nucleiCount",
                       "foregroundRatio", "objectCount", "method"):
                result[key] = value

    qc = read(out / "qc" / "result.json").get("metrics") or {}
    result["qcPassed"] = bool(qc.get("passed"))
    return result


def finish(out: Path, steps: list, started_at: str, code: int) -> int:
    elapsed = round(sum(step["seconds"] for step in steps), 2)
    (out / "analysis.json").write_text(json.dumps({
        "schemaVersion": "1.0",
        "analysisId": out.name,
        "sampleId": None,
        "tools": [step["tool"] for step in steps],
        "status": "completed" if code == 0 else "failed",
        "startedAt": started_at,
        "finishedAt": now(),
        "seconds": elapsed,
        "steps": steps,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    metrics = collect_summary(out)
    write_status(out, status="completed" if code == 0 else "failed",
                 seconds=elapsed, metrics=metrics, steps=steps, finishedAt=now())
    print(json.dumps({"ok": code == 0, "seconds": elapsed, "metrics": metrics,
                      "steps": steps}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
