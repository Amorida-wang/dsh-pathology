"""Deterministic fast path: one ``run_analysis`` subprocess, no model involved.

Kept as a thin wrapper so the fast mode and the agent mode share the same
execution code (``scripts/run_analysis.py``) and therefore the same artifact
layout and the same metric summary.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
SCRIPTS = ROOT / "scripts"
DATA = ROOT / "data"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from summary import collect_summary  # noqa: E402

SESSIONS: dict = {}
LOCK = threading.Lock()
STEP_LINE = re.compile(r"\[run_analysis\] (\S+): exit=(\d+) ([\d.]+)s")


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def emit(session_id: str, event: str, data: dict) -> None:
    with LOCK:
        SESSIONS.setdefault(session_id, {"events": []})["events"].append(
            {"event": event, "data": data}
        )


def manifest() -> dict:
    return json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))


def run_pipeline(sample_id: str, session_id: str) -> None:
    session = SESSIONS.setdefault(session_id, {"events": []})
    session.update({"sessionId": session_id, "sampleId": sample_id,
                    "status": "running", "startedAt": now(), "metrics": {}})
    analysis_dir = RUNS / session_id / "analysis-1"
    analysis_dir.mkdir(parents=True, exist_ok=True)
    emit(session_id, "analysis/start", {"sessionId": session_id, "analysisId": "analysis-1"})

    tmp = analysis_dir / ".tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "TMP": str(tmp),
        "TEMP": str(tmp),
    }
    cmd = [sys.executable, str(SCRIPTS / "run_analysis.py"),
           "--input", sample_id, "--out-dir", str(analysis_dir)]

    try:
        proc = subprocess.Popen(
            cmd, cwd=str(ROOT), env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", bufsize=1,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            match = STEP_LINE.search(line)
            if not match:
                continue
            tool, code, seconds = match.group(1), int(match.group(2)), float(match.group(3))
            emit(session_id, "tool/call", {"sessionId": session_id,
                                           "analysisId": "analysis-1", "tool": tool})
            emit(session_id, "tool/result", {
                "sessionId": session_id, "analysisId": "analysis-1", "tool": tool,
                "ok": code == 0, "durationMs": int(seconds * 1000), "metrics": {},
            })
        proc.wait(timeout=1800)
        ok = proc.returncode == 0
    except Exception as error:  # noqa: BLE001 - surface the failure to the browser
        session.update({"status": "failed", "finishedAt": now(),
                        "error": f"{type(error).__name__}: {error}"})
        emit(session_id, "session/end", {"sessionId": session_id, "status": "failed"})
        return

    metrics = collect_summary(analysis_dir)
    session.update({
        "status": "completed" if ok else "failed",
        "finishedAt": now(),
        "metrics": metrics,
        "analysisId": "analysis-1",
        "error": None if ok else "run_analysis 退出码非 0",
    })
    emit(session_id, "session/end", {
        "sessionId": session_id,
        "status": "completed" if ok else "failed",
    })


def start_session(sample_id: str, session_id: str) -> None:
    SESSIONS[session_id] = {"events": []}
    threading.Thread(target=run_pipeline, args=(sample_id, session_id), daemon=True).start()
