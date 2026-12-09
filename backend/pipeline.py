"""Run the pathology pipeline for one sample and record the evidence.

The FastAPI layer calls :func:`start_session` in a worker thread; the browser
polls ``GET /api/sessions/{id}`` for status and metrics.

Pipeline (analysis-1):
    segment(method=stardist) -> evaluate -> qc -> measure -> report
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
TOOLS = ROOT / "pathology_tools"
DATA = ROOT / "data"

SESSIONS: dict = {}
LOCK = threading.Lock()

DEFAULT_SEGMENT_PARAMS = [
    "--params", "method=stardist",
    "--params", "probThreshold=0.69",
    "--params", "nmsThreshold=0.3",
]


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def manifest() -> dict:
    return json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))


def sample_by_id(sample_id: str) -> dict:
    for sample in manifest()["samples"]:
        if sample["id"] == sample_id:
            return sample
    raise KeyError(sample_id)


def emit(session_id: str, event: str, data: dict) -> None:
    with LOCK:
        SESSIONS.setdefault(session_id, {"events": []})["events"].append(
            {"event": event, "data": data}
        )


def run_tool(session_id: str, analysis_id: str, tool: str, args: list) -> Optional[dict]:
    """Run one tool script and return its result.json (or None on failure)."""
    out_dir = RUNS / session_id / analysis_id / tool
    out_dir.mkdir(parents=True, exist_ok=True)
    emit(session_id, "tool/call", {"sessionId": session_id, "analysisId": analysis_id,
                                   "tool": tool})
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(TOOLS / (tool + ".py")), *args, "--out-dir", str(out_dir)],
        cwd=str(ROOT), capture_output=True, timeout=1800, encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
    )
    duration = int((time.perf_counter() - started) * 1000)
    result_path = out_dir / "result.json"
    payload = None
    if result_path.is_file():
        payload = json.loads(result_path.read_text(encoding="utf-8"))
    ok = bool(payload and payload.get("ok"))
    emit(session_id, "tool/result", {
        "sessionId": session_id, "analysisId": analysis_id, "tool": tool,
        "ok": ok, "durationMs": duration,
        "metrics": (payload or {}).get("metrics", {}),
        "artifacts": (payload or {}).get("artifacts", []),
        "error": (payload or {}).get("error") or (None if ok else {
            "code": "TOOL_FAILED",
            "message": (proc.stderr or proc.stdout or "")[-400:],
        }),
    })
    if not ok:
        return None
    return payload


def run_pipeline(sample_id: str, session_id: str) -> None:
    session = SESSIONS.setdefault(session_id, {"events": []})
    session.update({"sessionId": session_id, "sampleId": sample_id,
                    "status": "running", "startedAt": now(), "metrics": {}})
    analysis_id = "analysis-1"
    analysis_dir = RUNS / session_id / analysis_id
    analysis_dir.mkdir(parents=True, exist_ok=True)
    emit(session_id, "analysis/start", {"sessionId": session_id,
                                        "analysisId": analysis_id})

    try:
        sample = sample_by_id(sample_id)
        mask = str(DATA / sample["mask"])

        segment = run_tool(session_id, analysis_id, "segment",
                           ["--input", sample_id, *DEFAULT_SEGMENT_PARAMS])
        if not segment:
            raise RuntimeError("segment failed")
        instances = analysis_dir / "segment" / "artifacts" / "instances.png"
        binary = analysis_dir / "segment" / "artifacts" / "binary.png"

        evaluate = run_tool(session_id, analysis_id, "evaluate",
                            ["--input", str(binary), "--mask", mask])
        qc = run_tool(session_id, analysis_id, "qc",
                      ["--input", str(instances), "--mask", mask])
        measure = run_tool(session_id, analysis_id, "measure",
                           ["--input", str(instances)])
        run_tool(session_id, analysis_id, "report", ["--input", str(analysis_dir)])

        metrics = dict(segment.get("metrics", {}))
        metrics.update({k: v for k, v in (evaluate or {}).get("metrics", {}).items()
                        if k in ("dice", "iou", "precision", "recall")})
        metrics["qcPassed"] = bool((qc or {}).get("metrics", {}).get("passed"))
        metrics["objectCount"] = (measure or {}).get("metrics", {}).get("objectCount")

        analysis_meta = {
            "schemaVersion": "1.0", "analysisId": analysis_id,
            "task": "StarDist 分割 + 测量 + 质控 + 评价 + 报告",
            "sampleId": sample_id, "tools": ["segment", "evaluate", "qc", "measure", "report"],
            "status": "completed", "finishedAt": now(),
        }
        (analysis_dir / "analysis.json").write_text(
            json.dumps(analysis_meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        session.update({"status": "completed", "finishedAt": now(), "metrics": metrics,
                        "analysisId": analysis_id})
        emit(session_id, "session/end", {"sessionId": session_id, "status": "completed"})
    except Exception as error:  # noqa: BLE001 - surface the failure to the browser
        session.update({"status": "failed", "finishedAt": now(),
                        "error": f"{type(error).__name__}: {error}"})
        emit(session_id, "session/end", {"sessionId": session_id, "status": "failed"})


def start_session(sample_id: str, session_id: str) -> None:
    SESSIONS[session_id] = {"events": []}
    thread = threading.Thread(target=run_pipeline, args=(sample_id, session_id), daemon=True)
    thread.start()
