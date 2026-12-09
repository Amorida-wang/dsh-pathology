"""FastAPI backend implementing docs/api-contract.md.

Run with:
    python -m uvicorn backend.app:app --reload --port 8000
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .pipeline import RUNS, SESSIONS, manifest, sample_by_id, start_session

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FRONTEND = ROOT / "frontend"

app = FastAPI(title="DSH Pathology Agent", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> JSONResponse:
    return JSONResponse({"status": "ok", "samples": len(manifest()["samples"])})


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
    sample_id = payload.get("sampleId")
    if not sample_id:
        try:
            golden = json.loads((DATA / "samples.golden.json").read_text(encoding="utf-8"))
            sample_id = golden["ids"][0]
        except Exception:  # noqa: BLE001 - fall back to the first manifest entry
            sample_id = manifest()["samples"][0]["id"]
    session_id = payload.get("sessionId") or "s-%d" % int(time.time() * 1000)
    start_session(sample_id, session_id)
    return JSONResponse({"sessionId": session_id, "status": "running"}, status_code=202)


@app.get("/api/sessions/{session_id}")
def session_state(session_id: str) -> JSONResponse:
    session = SESSIONS.get(session_id)
    if session is None:
        return JSONResponse({"sessionId": session_id, "status": "unknown",
                             "analyses": [], "metrics": {}})
    return JSONResponse({
        "sessionId": session_id,
        "status": session.get("status"),
        "sampleId": session.get("sampleId"),
        "metrics": session.get("metrics", {}),
        "error": session.get("error"),
        "analyses": [{"id": session.get("analysisId", "analysis-1"),
                      "status": session.get("status")}],
        "events": session.get("events", []),
    })


@app.get("/api/sessions/{session_id}/events")
def session_events(session_id: str) -> StreamingResponse:
    def stream():
        sent = 0
        while True:
            session = SESSIONS.get(session_id)
            if session is None:
                break
            events = session.get("events", [])
            while sent < len(events):
                item = events[sent]
                yield "event: %s\ndata: %s\n\n" % (
                    item["event"], json.dumps(item["data"], ensure_ascii=False))
                sent += 1
            if session.get("status") in ("completed", "failed"):
                if sent >= len(events):
                    break
            time.sleep(0.4)

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/artifacts/{session_id}/{analysis_id}/{tool_name}/{path:path}")
def artifact(session_id: str, analysis_id: str, tool_name: str, path: str) -> FileResponse:
    base = (RUNS / session_id / analysis_id / tool_name).resolve()
    target = (base / path).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="ARTIFACT_NOT_FOUND")
    return FileResponse(target)


if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")
