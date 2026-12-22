"""FastAPI entry point for the Multimodal Voice-Based AI Interviewer."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import InterviewStore
from app.evaluator import evaluate_interview, generate_scorecard_markdown
from app.live_bridge import run_demo_session, run_live_gemini_session
from app.prompts import INTERVIEW_TRACKS

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

settings = get_settings()
store = InterviewStore(settings.db_path)

app = FastAPI(
    title="Multimodal Voice-Based AI Interviewer",
    description="Real-time voice & vision mock interviewer powered by Gemini 3.8 Live API and Gemini 4 Hydrogen.",
    version="1.0.0",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class CreateSessionRequest(BaseModel):
    candidate_name: str = Field(default="Candidate", min_length=1, max_length=80)
    track_id: str = Field(default="genai_ml")
    difficulty: str = Field(default="Mid")
    job_description: str = Field(default="", max_length=4000)
    resume_summary: str = Field(default="", max_length=4000)


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "mode": "live" if settings.live_enabled else "demo",
        "live_model": settings.live_model,
        "eval_model": settings.eval_model,
    }


@app.get("/api/tracks")
def list_tracks() -> list[dict[str, Any]]:
    return list(INTERVIEW_TRACKS.values())


@app.post("/api/sessions", status_code=201)
def create_session(req: CreateSessionRequest) -> dict[str, Any]:
    if req.track_id not in INTERVIEW_TRACKS:
        raise HTTPException(status_code=400, detail=f"Unknown track_id: {req.track_id}")
    if req.difficulty not in {"Junior", "Mid", "Senior"}:
        raise HTTPException(status_code=400, detail=f"Unknown difficulty: {req.difficulty}")
    mode = "live" if settings.live_enabled else "demo"
    return store.create_session(
        candidate_name=req.candidate_name.strip(),
        track_id=req.track_id,
        difficulty=req.difficulty,
        mode=mode,
        job_description=req.job_description,
        resume_summary=req.resume_summary,
    )


@app.get("/api/sessions")
def list_sessions() -> list[dict[str, Any]]:
    return store.list_sessions()


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> dict[str, Any]:
    session = store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@app.post("/api/sessions/{session_id}/evaluate")
def evaluate_session(session_id: str) -> dict[str, Any]:
    session = store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    store.end_session(session_id)
    scorecard, model_used = evaluate_interview(
        settings=settings,
        track_id=session["track_id"],
        difficulty=session["difficulty"],
        turns=session["transcript"],
    )
    store.save_evaluation(
        session_id=session_id,
        overall_score=scorecard.overall_score,
        recommendation=scorecard.recommendation,
        payload=scorecard.model_dump(),
        evaluator_model=model_used,
    )
    return store.get_session(session_id)  # type: ignore[return-value]


@app.get("/api/sessions/{session_id}/export.md", response_class=PlainTextResponse)
def export_markdown(session_id: str) -> PlainTextResponse:
    session = store.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    md = generate_scorecard_markdown(session)
    return PlainTextResponse(
        content=md,
        headers={"Content-Disposition": f'attachment; filename="interview-{session_id}.md"'},
    )


@app.websocket("/ws/interview/{session_id}")
async def interview_ws(ws: WebSocket, session_id: str) -> None:
    await ws.accept()
    session = store.get_session(session_id)
    if not session:
        await ws.send_json({"type": "error", "message": "Interview session not found."})
        await ws.close(code=1008)
        return

    try:
        if settings.live_enabled:
            await run_live_gemini_session(ws, settings, store, session_id, session)
        else:
            await run_demo_session(ws, store, session_id, session["track_id"])
    finally:
        store.end_session(session_id)
