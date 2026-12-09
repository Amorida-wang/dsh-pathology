"""FastAPI backend implementing docs/api-contract.md.

Run with:
    python -m pip install fastapi uvicorn
    python -m uvicorn backend.app:app --reload --port 8000
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .session import RUNS, new_session_id, run_task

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


def manifest() -> dict:
    path = DATA / "manifest.json"
    if not path.is_file():
        raise HTTPException(status_code=500, detail="data/manifest.json missing")
    return json.loads(path.read_text(encoding="utf-8"))


def sample_by_id(sample_id: str) -> dict:
    for sample in manifest().get("samples", []):
        if sample["id"] == sample_id:
            return sample
    raise HTTPException(status_code=404, detail="SAMPLE_NOT_FOUND")


@app.get("/api/samples")
def list_samples() -> JSONResponse:
    return JSONResponse(manifest().get("samples", []))


@app.get("/api/samples/{sample_id}/image")
def sample_image(sample_id: str, overlay: str | None = None) -> FileResponse:
    sample = sample_by_id(sample_id)
    key = "mask" if overlay == "mask" else "image"
    return FileResponse(DATA / sample[key])


@app.post("/api/task", status_code=202)
def create_task(payload: dict) -> JSONResponse:
    prompt = (payload or {}).get("prompt", "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="EMPTY_PROMPT")
    session_id = payload.get("sessionId") or new_session_id()
    try:
        run_task(prompt, session_id)
    except NotImplementedError:
        # Skeleton behaviour: accept the task, report it as queued, do not run.
        return JSONResponse({"sessionId": session_id, "status": "queued"}, status_code=202)
    return JSONResponse({"sessionId": session_id, "status": "running"}, status_code=202)


@app.get("/api/sessions/{session_id}")
def session_state(session_id: str) -> JSONResponse:
    session_dir = RUNS / session_id
    analyses = []
    if session_dir.is_dir():
        for analysis_dir in sorted(session_dir.iterdir()):
            if not analysis_dir.is_dir():
                continue
            tools = [p.name for p in analysis_dir.iterdir() if p.is_dir()]
            analyses.append({"id": analysis_dir.name, "status": "completed", "tools": tools})
    return JSONResponse({"sessionId": session_id,
                         "status": "completed" if analyses else "queued",
                         "analyses": analyses})


@app.get("/api/sessions/{session_id}/events")
def session_events(session_id: str) -> StreamingResponse:
    def stream():
        yield "event: analysis/start\n"
        yield f"data: {json.dumps({'sessionId': session_id, 'analysisId': 'analysis-1'})}\n\n"
        yield "event: session/end\n"
        yield f"data: {json.dumps({'sessionId': session_id, 'status': 'completed'})}\n\n"

    # TODO: forward real events from the DSH runtime instead of a placeholder.
    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/api/artifacts/{session_id}/{analysis_id}/{tool_name}/{path:path}")
def artifact(session_id: str, analysis_id: str, tool_name: str, path: str) -> FileResponse:
    target = (RUNS / session_id / analysis_id / tool_name / path).resolve()
    base = (RUNS / session_id / analysis_id / tool_name).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="ARTIFACT_NOT_FOUND")
    return FileResponse(target)


if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")