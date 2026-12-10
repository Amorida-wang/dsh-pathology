"""FastAPI backend implementing docs/api-contract.md.

Two execution modes for ``POST /api/task``:

- ``mode = "agent"`` (default): a real DSH agent decides which tools to call.
- ``mode = "fast"``: the deterministic pipeline in ``pipeline.py``.

Run with:
    python -m uvicorn backend.app:app --port 8000
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import agent_runner, pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FRONTEND = ROOT / "frontend"
RUNS = ROOT / "runs"


def _load_dotenv() -> None:
    """Load ``<repo>/.env`` without overriding an already exported variable."""
    path = ROOT / ".env"
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

app = FastAPI(title="DSH Pathology Agent", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def manifest() -> dict:
    return json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))


def sample_by_id(sample_id: str) -> dict:
    for sample in manifest()["samples"]:
        if sample["id"] == sample_id:
            return sample
    raise KeyError(sample_id)


def lookup_session(session_id: str) -> Optional[dict]:
    return agent_runner.SESSIONS.get(session_id) or pipeline.SESSIONS.get(session_id)


@app.get("/api/health")
def health() -> JSONResponse:
    python = agent_runner.agent_python()
    return JSONResponse({
        "status": "ok",
        "samples": len(manifest()["samples"]),
        "agentPython": str(python) if python else None,
        "apiKey": bool(__import__("os").environ.get("DEEPSEEK_API_KEY")),
    })


@app.get("/api/samples")
def list_samples() -> JSONResponse:
    return JSONResponse(manifest()["samples"])


@app.get("/api/samples/{sample_id}/image")
def sample_image(sample_id: str, overlay: Optional[str] = None) -> FileResponse:
    try:
        sample = sample_by_id(sample_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="SAMPLE_NOT_FOUND")
    key = "mask" if overlay == "mask" else "image"
    return FileResponse(DATA / sample[key])


@app.post("/api/task", status_code=202)
def create_task(payload: dict) -> JSONResponse:
    prompt = (payload or {}).get("prompt", "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="EMPTY_PROMPT")
    mode = (payload or {}).get("mode") or "agent"
    fallback = False
    if mode == "agent" and not os.environ.get("DEEPSEEK_API_KEY"):
        mode = "fast"
        fallback = True
    sample_id = payload.get("sampleId")
    if not sample_id:
        try:
            golden = json.loads((DATA / "samples.golden.json").read_text(encoding="utf-8"))
            sample_id = golden["ids"][0]
        except Exception:  # noqa: BLE001 - fall back to the first manifest entry
            sample_id = manifest()["samples"][0]["id"]
    session_id = payload.get("sessionId") or "s-%d" % int(time.time() * 1000)

    if mode == "fast":
        pipeline.start_session(sample_id, session_id)
    else:
        agent_runner.start_agent_session(session_id, prompt, str(sample_id))
    return JSONResponse({"sessionId": session_id, "status": "running", "mode": mode, "fallback": fallback},
                        status_code=202)


@app.get("/api/sessions/{session_id}")
def session_state(session_id: str) -> JSONResponse:
    session = lookup_session(session_id)
    if session is None:
        return JSONResponse({"sessionId": session_id, "status": "unknown",
                             "analyses": [], "metrics": {}})
    return JSONResponse({
        "sessionId": session_id,
        "status": session.get("status"),
        "sampleId": session.get("sampleId"),
        "metrics": session.get("metrics", {}),
        "error": session.get("error"),
        "reportPath": session.get("reportPath"),
        "notesPath": session.get("notesPath"),
        "analyses": [{"id": session.get("analysisId", "analysis-1"),
                      "status": session.get("status")}],
        "events": session.get("events", []),
    })


@app.get("/api/sessions/{session_id}/events")
def session_events(session_id: str) -> StreamingResponse:
    def stream():
        sent = 0
        while True:
            session = lookup_session(session_id)
            if session is None:
                break
            events = session.get("events", [])
            while sent < len(events):
                item = events[sent]
                yield "event: %s\ndata: %s\n\n" % (
                    item["event"], json.dumps(item["data"], ensure_ascii=False))
                sent += 1
            if session.get("status") in ("completed", "failed") and sent >= len(events):
                break
            time.sleep(0.4)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/sessions/{session_id}/notes")
def session_notes(session_id: str) -> JSONResponse:
    path = RUNS / session_id / "analysis-1" / "agent-notes.md"
    if not path.is_file():
        return JSONResponse({"notes": None})
    return JSONResponse({"notes": path.read_text(encoding="utf-8", errors="replace")})


@app.get("/api/artifacts/{session_id}/{analysis_id}/{tool_name}/{path:path}")
def artifact(session_id: str, analysis_id: str, tool_name: str, path: str) -> FileResponse:
    base = (RUNS / session_id / analysis_id / tool_name).resolve()
    target = (base / path).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="ARTIFACT_NOT_FOUND")
    return FileResponse(target)


if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")
