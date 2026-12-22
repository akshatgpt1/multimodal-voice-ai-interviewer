"""Unit and integration tests for the Multimodal Voice-Based AI Interviewer."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.audio_utils import (
    build_sine_pcm16,
    decode_base64_bytes,
    encode_base64_bytes,
    is_valid_pcm16_frame,
    pcm16_duration_ms,
)
from app.db import InterviewStore
from app.evaluator import generate_scorecard_markdown, heuristic_scorecard
from app.main import app
from app.prompts import INTERVIEW_TRACKS, build_interviewer_system_instruction


def test_audio_pcm_helpers() -> None:
    pcm = build_sine_pcm16(freq_hz=440.0, duration_ms=100, sample_rate=16000)
    assert is_valid_pcm16_frame(pcm)
    assert not is_valid_pcm16_frame(b"\x00")
    assert round(pcm16_duration_ms(len(pcm), sample_rate=16000), 1) == 100.0

    b64 = encode_base64_bytes(pcm)
    assert decode_base64_bytes(f"data:audio/pcm;base64,{b64}") == pcm


def test_prompt_builder_includes_context() -> None:
    prompt = build_interviewer_system_instruction(
        track_id="appsec",
        difficulty="Senior",
        candidate_name="Akshat",
        job_description="LLM Security Trainer",
        resume_summary="Built trajectory auditor and patch verifier.",
    )
    assert "Akshat" in prompt
    assert "Senior" in prompt
    assert "LLM Security Trainer" in prompt
    assert "Built trajectory auditor" in prompt
    assert "CWE-22" in prompt or "path traversal" in prompt.lower()


def test_sqlite_store_lifecycle() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = InterviewStore(Path(tmp) / "test.db")
        session = store.create_session("Akshat", "genai_ml", "Mid", "demo")
        sid = session["id"]
        store.add_turn(sid, "interviewer", "Tell me about your RAG pipeline.", "text")
        store.add_turn(sid, "candidate", "I used chunking, hybrid retrieval, latency caching, and eval harnesses.", "text")
        scorecard = heuristic_scorecard("genai_ml", store.get_session(sid)["transcript"])  # type: ignore[index]
        store.save_evaluation(sid, scorecard.overall_score, scorecard.recommendation, scorecard.model_dump(), "heuristic-demo")
        store.end_session(sid)

        loaded = store.get_session(sid)
        assert loaded is not None
        assert loaded["status"] == "completed"
        assert len(loaded["transcript"]) == 2
        assert loaded["evaluation"]["overall_score"] == scorecard.overall_score

        md = generate_scorecard_markdown(loaded)
        assert "# Interview Evaluation Report" in md
        assert scorecard.recommendation in md


def test_api_endpoints_and_demo_websocket() -> None:
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    tracks = client.get("/api/tracks")
    assert tracks.status_code == 200
    assert len(tracks.json()) == len(INTERVIEW_TRACKS)

    created = client.post(
        "/api/sessions",
        json={"candidate_name": "Akshat", "track_id": "genai_ml", "difficulty": "Mid"},
    )
    assert created.status_code == 201
    sid = created.json()["id"]

    with client.websocket_connect(f"/ws/interview/{sid}") as ws:
        status_msg = ws.receive_json()
        assert status_msg["type"] == "status"
        opening = ws.receive_json()
        assert opening["type"] == "transcript"
        assert opening["speaker"] == "interviewer"

        ws.send_json({"type": "text", "text": "We measured RAG faithfulness, latency trade-offs, and regression tests."})
        echoed = ws.receive_json()
        assert echoed["speaker"] == "candidate"
        reply = ws.receive_json()
        assert reply["speaker"] == "interviewer"

        ws.send_json({"type": "end"})

    evaluated = client.post(f"/api/sessions/{sid}/evaluate")
    assert evaluated.status_code == 200
    assert evaluated.json()["evaluation"] is not None

    export = client.get(f"/api/sessions/{sid}/export.md")
    assert export.status_code == 200
    assert "# Interview Evaluation Report" in export.text
