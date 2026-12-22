"""Experiment 2: agent capability checks through the real agent entry point.

Runs the same prompt+task stack the web backend uses (runs/<sid>/task.md plus
``agent/run_agent.py``) for a few representative instructions and records what
the agent did:

1. single method  -> only StarDist should run
2. two methods    -> StarDist + SAM, not Cellpose
3. three methods  -> all three
4. missing weight -> Cellpose weight hidden, agent must say what is missing
5. notes          -> agent-written analysis numbers must match the script metrics

Usage (use the interpreter that has deepseek_harness):
    python scripts/run_agent_tests.py
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
TASK = ROOT / "agent" / "prompts" / "task.md"
SAMPLE = "TCGA-2Z-A9J9-01A-01-TS1"
CP_WEIGHT = ROOT / "models" / "cellpose" / "cpsam"

CASES = [
    {"key": "single", "sid": "at-single",
     "prompt": "只使用 StarDist 对当前样本做细胞核分割、实例测量与质控，给出 Dice/IoU 并生成报告。"},
    {"key": "two", "sid": "at-two",
     "prompt": "对比 StarDist 和 SAM 两种方法分割当前样本，给出两者的 Dice/IoU 并生成对比报告。"},
    {"key": "three", "sid": "at-three",
     "prompt": "用 StarDist、SAM、Cellpose 三种方法分割当前样本并对比。"},
    {"key": "missing", "sid": "at-missing", "hide_cellpose": True,
     "prompt": "用 Cellpose 对当前样本做分割并生成报告。"},
]


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_env_key() -> str:
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DEEPSEEK_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"')
    return os.environ.get("DEEPSEEK_API_KEY", "")


def build_task(session_id: str, prompt: str) -> str:
    header = "\n".join([
        "## 本次会话",
        f"- session id: `{session_id}`",
        f"- sample id: `{SAMPLE}`",
        f"- 产物根目录: `runs/{session_id}/`",
        f"- 第一轮产物写到 `runs/{session_id}/analysis-1/<tool>/`。",
        "- 工作目录就是仓库根目录。",
        "",
        "## 用户指令",
        prompt.strip(),
        "",
        "---",
        "",
    ])
    return header + TASK.read_text(encoding="utf-8")


def inspect(session_id: str) -> dict:
    analysis = RUNS / session_id / "analysis-1"
    methods = sorted(p.parent.name[len("segment-"):]
                     for p in analysis.glob("segment-*/result.json"))
    if not methods and (analysis / "segment" / "result.json").is_file():
        methods = ["default"]
    report = analysis / "report" / "artifacts" / "report.md"
    session_file = RUNS / session_id / "session.json"
    payload = json.loads(session_file.read_text(encoding="utf-8")) if session_file.is_file() else {}
    response = payload.get("finalResponse") or ""
    return {
        "methods": methods,
        "report": report.is_file(),
        "finishReason": payload.get("finishReason"),
        "seconds": None,
        "response": response,
        "notesFile": (analysis / "agent-notes.md").is_file(),
    }


def run_case(case: dict, python: str, api_key: str) -> dict:
    sid = case["sid"]
    task_dir = RUNS / sid
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "task.md").write_text(build_task(sid, case["prompt"]), encoding="utf-8")

    hidden = None
    if case.get("hide_cellpose") and CP_WEIGHT.is_file():
        hidden = CP_WEIGHT.with_suffix(".hidden")
        CP_WEIGHT.replace(hidden)

    env = {
        **os.environ,
        "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
        "DSH_HOME": str(ROOT / ".dsh-home"),
        "DEEPSEEK_API_KEY": api_key,
    }
    started = time.perf_counter()
    log_path = task_dir / "agent.log"
    try:
        with log_path.open("w", encoding="utf-8", errors="replace") as log:
            subprocess.run(
                [python, str(ROOT / "agent" / "run_agent.py"),
                 "--task-file", str(task_dir / "task.md"), "--session-id", sid],
                cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT,
                timeout=1200,
            )
    finally:
        if hidden is not None and hidden.is_file() and not CP_WEIGHT.exists():
            hidden.replace(CP_WEIGHT)

    result = inspect(sid)
    result.update({
        "key": case["key"], "sessionId": sid, "prompt": case["prompt"],
        "seconds": round(time.perf_counter() - started, 1),
        "cellposeWeightRestored": CP_WEIGHT.is_file(),
    })
    return result


def notes_check(session_id: str, python: str, api_key: str) -> dict:
    """Generate agent notes for a finished run and compare numbers to metrics."""
    analysis = RUNS / session_id / "analysis-1"
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
           "DSH_HOME": str(ROOT / ".dsh-home"), "DEEPSEEK_API_KEY": api_key}
    subprocess.run(
        [python, str(ROOT / "scripts" / "agent_report.py"),
         "--run-dir", str(analysis), "--session-id", f"{session_id}-notes"],
        cwd=str(ROOT), env=env, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=600,
    )
    notes_file = analysis / "agent-notes.md"
    text = notes_file.read_text(encoding="utf-8") if notes_file.is_file() else ""

    sys.path.insert(0, str(ROOT / "scripts"))
    from summary import collect_methods  # noqa: E402
    metric_values: list = []
    for payload in collect_methods(analysis).values():
        for part in ("segment", "evaluate", "measure"):
            for value in ((payload.get(part) or {}).get("metrics") or {}).values():
                if isinstance(value, (int, float)):
                    metric_values.append(float(value))

    numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    matched, unmatched = [], []
    for number in numbers:
        if any(abs(number - value) <= 0.0005 for value in metric_values):
            matched.append(number)
        elif number >= 10:  # ignore digits that come from the sample id
            unmatched.append(number)

    return {
        "sessionId": session_id,
        "notesFile": notes_file.is_file(),
        "notes": text.strip(),
        "citedNumbers": matched,
        "unmatchedNumbers": unmatched,
        "numericConsistent": not unmatched,
    }

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="", help="comma separated case keys")
    parser.add_argument("--tag", default="", help="session id suffix; defaults to a timestamp")
    parser.add_argument("--notes-only", default="", help="only run the notes check on an existing session")
    args = parser.parse_args()
    python = sys.executable
    api_key = load_env_key()

    if args.notes_only:
        check = notes_check(args.notes_only, python, api_key)
        out = RUNS / "agent-tests"
        out.mkdir(parents=True, exist_ok=True)
        (out / "notes-check.json").write_text(
            json.dumps(check, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("cited:", check["citedNumbers"])
        print("unmatched:", check["unmatchedNumbers"])
        print("consistent:", check["numericConsistent"])
        return 0

    wanted = [k.strip() for k in args.only.split(",") if k.strip()]
    cases = [c for c in CASES if not wanted or c["key"] in wanted]
    tag = args.tag or time.strftime("%H%M%S")
    cases = [dict(c, sid=f"at-{c['key']}-{tag}") for c in cases]

    results = []
    print(f"[agent-tests] {len(cases)} cases, interpreter={python}", flush=True)
    for case in cases:
        print(f"[agent-tests] running {case['key']} ...", flush=True)
        result = run_case(case, python, api_key)
        results.append(result)
        print(f"[agent-tests] {case['key']}: methods={result['methods']} "
              f"report={result['report']} finish={result['finishReason']} "
              f"{result['seconds']}s", flush=True)

    out = RUNS / "agent-tests"
    out.mkdir(parents=True, exist_ok=True)
    notes = None
    three = next((r for r in results if r["key"] == "three"), None)
    if three:
        print("[agent-tests] checking notes consistency ...", flush=True)
        notes = notes_check(three["sessionId"], python, api_key)
        print(f"[agent-tests] notes dice={notes['checks']['dice']} "
              f"iou={notes['checks']['iou']} n={notes['checks']['nucleiCount']}", flush=True)

    payload = {
        "schemaVersion": "1.0",
        "generatedAt": now(),
        "sample": SAMPLE,
        "cases": results,
        "notesCheck": notes,
    }
    (out / "results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["| 用例 | 指令 | 实际方法 | 报告 | finish | 用时 |",
             "|---|---|---|---|---|---:|"]
    for r in results:
        methods = ", ".join(r["methods"]) if r["methods"] else "（无）"
        lines.append(f"| {r['key']} | {r['prompt'][:26]} | {methods} | "
                     f"{'有' if r['report'] else '无'} | {r['finishReason']} | {r['seconds']}s |")
    table = "\n".join(lines)
    (out / "results.md").write_text(table + "\n", encoding="utf-8")
    print("\n" + table, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
