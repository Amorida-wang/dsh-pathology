"""Run the real DSH agent for one web session.

The browser posts a task; this module spawns ``agent/run_agent.py`` with the
Python interpreter that has the DSH SDK installed, streams its output as SSE
events, and collects the metrics the tools wrote under ``runs/<sessionId>/``.

Unlike ``pipeline.py`` (deterministic, fixed order), here a model decides which
tool to call and when.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
TASK_FILE = ROOT / "agent" / "prompts" / "task.md"
AGENT_TIMEOUT = int(os.environ.get("DSH_AGENT_TIMEOUT", "900"))

SESSIONS: dict = {}
LOCK = threading.Lock()


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def emit(session_id: str, event: str, data: dict) -> None:
    with LOCK:
        session = SESSIONS.setdefault(session_id, {"events": []})
        session["events"].append({"event": event, "data": data})


def agent_python() -> Optional[Path]:
    """Interpreter that can import deepseek_harness.

    Prefer a venv's ``python.exe``. Some sandboxed parents cannot launch the
    venv redirector, so :func:`agent_launch` falls back to the base interpreter
    with the venv's site-packages on ``PYTHONPATH``.
    """
    candidates = []
    configured = os.environ.get("AGENT_PYTHON") or os.environ.get("DSH_AGENT_PYTHON")
    if configured:
        candidates.append(Path(configured))
    candidates += [
        ROOT / ".venv-agent" / "Scripts" / "python.exe",
        ROOT.parent / "little_demo" / ".venv" / "Scripts" / "python.exe",
        Path(sys.executable),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def agent_launch(python: Path) -> tuple[list, dict]:
    """Return (argv prefix, extra env) that reliably starts the SDK agent."""
    extra: dict = {}
    venv_dir = python.parents[1]
    config = venv_dir / "pyvenv.cfg"
    site = venv_dir / "Lib" / "site-packages"
    if config.is_file() and site.is_dir():
        home = None
        for line in config.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("home"):
                home = line.split("=", 1)[1].strip()
                break
        if home:
            base = Path(home) / "python.exe"
            if base.is_file():
                extra["PYTHONPATH"] = os.pathsep.join(
                    [str(site)] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])
                )
                return [str(base)], extra
    return [str(python)], extra



def collect_metrics(session_id: str) -> dict:
    metrics: dict = {}
    base = RUNS / session_id
    if not base.is_dir():
        return metrics
    for result_path in sorted(base.glob("analysis-*/*/result.json")):
        try:
            data = json.loads(result_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - a broken tool result must not kill the run
            continue
        tool = data.get("tool") or result_path.parent.name
        values = data.get("metrics") or {}
        if tool == "segment":
            for key in ("nucleiCount", "foregroundRatio", "method"):
                if key in values:
                    metrics[key] = values[key]
        elif tool == "evaluate":
            for key in ("dice", "iou", "precision", "recall"):
                if key in values:
                    metrics[key] = values[key]
        elif tool == "qc":
            metrics["qcPassed"] = bool(values.get("passed"))
        elif tool == "measure":
            metrics["objectCount"] = values.get("objectCount")
    return metrics


def write_agent_notes(session_id: str) -> Optional[Path]:
    """Ask the agent to summarise the run into ``analysis-1/agent-notes.md``."""
    analysis = RUNS / session_id / "analysis-1"
    if not analysis.is_dir():
        return None
    python = agent_python()
    if python is None:
        return None
    argv_prefix, extra_env = agent_launch(python)
    env = {
        **os.environ, **extra_env,
        "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
        "DSH_HOME": os.environ.get("DSH_AGENT_HOME") or str(ROOT / ".dsh-home"),
    }
    try:
        subprocess.run(
            [*argv_prefix, str(ROOT / "scripts" / "agent_report.py"),
             "--run-dir", str(analysis), "--session-id", f"{session_id}-notes"],
            cwd=str(ROOT), env=env, capture_output=True, timeout=240,
            encoding="utf-8", errors="replace",
        )
    except Exception:  # noqa: BLE001 - notes are best-effort
        return None
    notes = analysis / "agent-notes.md"
    if not notes.is_file():
        return None
    try:
        emit(session_id, "agent/notes", {
            "sessionId": session_id,
            "text": notes.read_text(encoding="utf-8", errors="replace"),
        })
    except Exception:  # noqa: BLE001
        pass
    return notes


def _build_task(session_id: str, prompt: str, sample_id: str = "") -> str:
    task_file_text = TASK_FILE.read_text(encoding="utf-8") if TASK_FILE.is_file() else ""
    header = "\n".join([
        "## 本次会话",
        f"- session id: `{session_id}`",
        f"- sample id: `{sample_id}`",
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
    return header + task_file_text


def _pump(proc: subprocess.Popen, session_id: str, bucket: list) -> None:
    assert proc.stdout is not None
    for raw in proc.stdout:
        line = raw.rstrip("\n")
        if not line:
            continue
        bucket.append(line)
        emit(session_id, "agent/log", {"sessionId": session_id, "line": line})


def _tail_session_log(session_id: str, stop: threading.Event) -> None:
    """Stream the DSH session JSONL into the browser while the agent works."""
    sessions_root = Path(os.environ.get("DSH_AGENT_HOME") or (ROOT / ".dsh-home")) / "sessions"
    path: Optional[Path] = None
    offset = 0
    while not stop.is_set():
        if path is None:
            matches = list(sessions_root.glob(f"*/{session_id}/session.v3.jsonl"))
            if matches:
                path = matches[0]
        if path is not None and path.is_file():
            try:
                with path.open("r", encoding="utf-8", errors="replace") as handle:
                    handle.seek(offset)
                    for line in handle:
                        offset += len(line.encode("utf-8"))
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        kind = event.get("type")
                        data = event.get("data") or {}
                        if kind == "tool/call":
                            arguments = data.get("arguments") or ""
                            tool = data.get("name") or "tool"
                            if "pathology_tools" in arguments:
                                tool = arguments.split("pathology_tools")[-1].split(".py")[0].strip('\\\\/ "')
                            emit(session_id, "tool/call", {
                                "sessionId": session_id, "analysisId": "analysis-1",
                                "tool": tool, "args": arguments[:300],
                            })

            except Exception:  # noqa: BLE001 - tailing must never break the run
                pass
        stop.wait(0.5)


def _run(session_id: str, prompt: str, sample_id: str = "") -> None:
    session = SESSIONS.setdefault(session_id, {"events": []})
    session.update({"status": "running", "startedAt": now()})

    python = agent_python()
    if python is None:
        session.update({"status": "failed", "error": "找不到装有 deepseek_harness 的 Python"})
        emit(session_id, "session/end", {"sessionId": session_id, "status": "failed"})
        return

    task_dir = RUNS / session_id
    task_dir.mkdir(parents=True, exist_ok=True)
    task_path = task_dir / "task.md"
    task_path.write_text(_build_task(session_id, prompt, sample_id), encoding="utf-8")

    env = {
        **os.environ,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        # Always project-local: the machine-wide DSH_HOME belongs to the desktop
        # client and is not writable from this process.
        "DSH_HOME": os.environ.get("DSH_AGENT_HOME") or str(ROOT / ".dsh-home"),
    }
    emit(session_id, "analysis/start", {"sessionId": session_id, "analysisId": "analysis-1"})

    bucket: list = []
    output_text = ""
    try:
        argv_prefix, extra_env = agent_launch(python)
        env.update(extra_env)
        proc = subprocess.Popen(
            [*argv_prefix, str(ROOT / "agent" / "run_agent.py"),
             "--task-file", str(task_path), "--session-id", session_id],
            cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        pump = threading.Thread(target=_pump, args=(proc, session_id, bucket), daemon=True)
        pump.start()
        stop_tail = threading.Event()
        tail = threading.Thread(target=_tail_session_log, args=(session_id, stop_tail), daemon=True)
        tail.start()
        try:
            proc.wait(timeout=AGENT_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.kill()
            stop_tail.set()
            session.update({"status": "failed", "error": f"agent 超时（>{AGENT_TIMEOUT}s）"})
            emit(session_id, "session/end", {"sessionId": session_id, "status": "failed"})
            return
        stop_tail.set()
        pump.join(timeout=5)
        output_text = "\n".join(bucket[-120:])
    except Exception as error:  # noqa: BLE001 - surface to the browser
        session.update({"status": "failed", "error": f"{type(error).__name__}: {error}"})
        emit(session_id, "session/end", {"sessionId": session_id, "status": "failed"})
        return

    metrics = collect_metrics(session_id)
    notes = write_agent_notes(session_id)
    report = RUNS / session_id / "analysis-1" / "report" / "artifacts" / "report.md"
    session.update({
        "status": "completed" if proc.returncode == 0 else "failed",
        "finishedAt": now(),
        "metrics": metrics,
        "returnCode": proc.returncode,
        "reportPath": str(report) if report.is_file() else None,
        "notesPath": str(notes) if notes else None,
        "error": None if proc.returncode == 0 else f"agent 退出码 {proc.returncode}",
    })
    emit(session_id, "agent/text", {"sessionId": session_id, "text": output_text[-4000:]})
    emit(session_id, "tool/result", {
        "sessionId": session_id, "analysisId": "analysis-1", "tool": "agent",
        "ok": proc.returncode == 0, "durationMs": 0, "metrics": metrics,
    })
    emit(session_id, "session/end", {
        "sessionId": session_id,
        "status": "completed" if proc.returncode == 0 else "failed",
    })


def start_agent_session(session_id: str, prompt: str, sample_id: str = "") -> None:
    SESSIONS[session_id] = {"events": [], "status": "queued"}
    threading.Thread(target=_run, args=(session_id, prompt, sample_id), daemon=True).start()
