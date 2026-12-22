"""Post-interview structured scorecard evaluation using Gemini Interactions API."""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.config import Settings
from app.prompts import INTERVIEW_TRACKS


class DimensionScore(BaseModel):
    dimension: str = Field(description="Rubric dimension name.")
    score: int = Field(ge=1, le=5, description="Score from 1 (weak) to 5 (exceptional).")
    evidence: str = Field(description="Specific observation grounded in the transcript.")


class InterviewScorecard(BaseModel):
    overall_score: float = Field(ge=1.0, le=5.0, description="Weighted average score (1.0–5.0).")
    recommendation: Literal["Strong Hire", "Hire", "Lean Hire", "No Hire"] = Field(
        description="Calibration hiring recommendation."
    )
    executive_summary: str = Field(description="2–3 sentence overall assessment.")
    dimensions: list[DimensionScore] = Field(description="Scored rubric dimensions.")
    strengths: list[str] = Field(description="Concrete strengths observed.")
    improvement_areas: list[str] = Field(description="Specific gaps or missed opportunities.")
    recommended_study_topics: list[str] = Field(description="Actionable follow-up topics to practice.")


def format_transcript(turns: list[dict[str, Any]]) -> str:
    """Render transcript rows into a clean speaker-labeled script."""
    lines: list[str] = []
    for idx, turn in enumerate(turns, start=1):
        speaker = "Interviewer" if turn.get("speaker") == "interviewer" else "Candidate"
        modality = turn.get("modality", "voice")
        lines.append(f"[{idx}] {speaker} ({modality}): {turn.get('text', '').strip()}")
    return "\n".join(lines)


def heuristic_scorecard(track_id: str, turns: list[dict[str, Any]]) -> InterviewScorecard:
    """Deterministic offline scorecard used in Demo Mode or when no API key is set."""
    candidate_turns = [t for t in turns if t.get("speaker") == "candidate"]
    total_words = sum(len(t.get("text", "").split()) for t in candidate_turns)
    avg_words = total_words / max(len(candidate_turns), 1)

    depth_score = 4 if avg_words >= 35 else 3 if avg_words >= 18 else 2
    comm_score = 4 if len(candidate_turns) >= 2 and total_words >= 40 else 3
    tech_score = 4 if any(
        kw in " ".join(t.get("text", "").lower() for t in candidate_turns)
        for kw in ("latency", "eval", "trade-off", "tradeoff", "scale", "test", "rag", "security", "cache", "metric")
    ) else 3

    overall = round((depth_score + comm_score + tech_score + 3) / 4.0, 2)
    recommendation: Literal["Strong Hire", "Hire", "Lean Hire", "No Hire"] = (
        "Hire" if overall >= 3.75 else "Lean Hire" if overall >= 3.0 else "No Hire"
    )
    track_title = INTERVIEW_TRACKS.get(track_id, INTERVIEW_TRACKS["genai_ml"])["title"]

    return InterviewScorecard(
        overall_score=overall,
        recommendation=recommendation,
        executive_summary=(
            f"Demo-mode heuristic evaluation for the {track_title} interview based on "
            f"{len(candidate_turns)} candidate turn(s) and {total_words} spoken/typed words. "
            "Set GEMINI_API_KEY in .env to generate full LLM-grounded evaluations with Gemini."
        ),
        dimensions=[
            DimensionScore(
                dimension="Technical Accuracy",
                score=tech_score,
                evidence="Keyword & domain signal check across candidate responses (heuristic demo mode).",
            ),
            DimensionScore(
                dimension="Problem Solving & Depth",
                score=depth_score,
                evidence=f"Average response length was {avg_words:.1f} words across {len(candidate_turns)} turn(s).",
            ),
            DimensionScore(
                dimension="Communication Clarity",
                score=comm_score,
                evidence="Structured turn engagement evaluated offline without API calls.",
            ),
            DimensionScore(
                dimension="Role Alignment",
                score=3,
                evidence=f"Aligned against baseline expectations for {track_title}.",
            ),
        ],
        strengths=[
            "Completed interactive multi-turn interview session with structured transcript capture.",
            "Responses stayed concise and conversational." if avg_words <= 120 else "Provided detailed explanations.",
        ],
        improvement_areas=[
            "Quantify outcomes and latency/accuracy trade-offs more explicitly.",
            "Enable GEMINI_API_KEY for full rubric-grounded qualitative feedback.",
        ],
        recommended_study_topics=[
            "End-to-end evaluation metrics and regression testing",
            "System trade-offs under real-world failure modes",
        ],
    )


def generate_scorecard_markdown(session: dict[str, Any]) -> str:
    """Export a completed interview session & scorecard as a clean Markdown report."""
    ev = session.get("evaluation") or {}
    track = INTERVIEW_TRACKS.get(session.get("track_id", ""), {})
    lines = [
        f"# Interview Evaluation Report — {track.get('title', session.get('track_id', 'Interview'))}",
        "",
        f"- **Candidate**: {session.get('candidate_name', 'Candidate')}",
        f"- **Difficulty**: {session.get('difficulty', 'Mid')}",
        f"- **Session ID**: `{session.get('id', '')}`",
        f"- **Overall Score**: **{ev.get('overall_score', 'N/A')} / 5.0**",
        f"- **Recommendation**: **{ev.get('recommendation', 'N/A')}**",
        f"- **Evaluator**: `{ev.get('evaluator_model', 'N/A')}`",
        "",
        "## Executive Summary",
        ev.get("executive_summary", "No evaluation available yet."),
        "",
        "## Rubric Breakdown",
        "| Dimension | Score | Evidence |",
        "| :--- | :---: | :--- |",
    ]
    for dim in ev.get("dimensions", []):
        lines.append(f"| {dim['dimension']} | {dim['score']} / 5 | {dim['evidence']} |")
    lines.extend(["", "## Strengths"])
    for item in ev.get("strengths", []):
        lines.append(f"- {item}")
    lines.extend(["", "## Areas for Improvement"])
    for item in ev.get("improvement_areas", []):
        lines.append(f"- {item}")
    lines.extend(["", "## Recommended Study Topics"])
    for item in ev.get("recommended_study_topics", []):
        lines.append(f"- {item}")
    lines.extend(["", "## Transcript", "```text", format_transcript(session.get("transcript", [])), "```", ""])
    return "\n".join(lines)


def evaluate_interview(
    settings: Settings,
    track_id: str,
    difficulty: str,
    turns: list[dict[str, Any]],
) -> tuple[InterviewScorecard, str]:
    """Evaluate a completed interview via Gemini Interactions API (with offline fallback)."""
    if not settings.live_enabled:
        return heuristic_scorecard(track_id, turns), "heuristic-demo"

    from google import genai

    track = INTERVIEW_TRACKS.get(track_id, INTERVIEW_TRACKS["genai_ml"])
    transcript_text = format_transcript(turns) or "(No transcript captured.)"
    prompt = f"""You are a calibrated hiring committee reviewer.
Evaluate this {difficulty}-level {track['title']} interview strictly from the transcript below.
Rubric priorities: {', '.join(track['rubric_highlights'])}.

Score these four dimensions on a 1–5 scale with concrete transcript evidence:
1. Technical Accuracy
2. Problem Solving & Depth
3. Communication Clarity
4. Role Alignment

Transcript:
{transcript_text}
"""
    client = genai.Client(api_key=settings.gemini_api_key)
    interaction = client.interactions.create(
        model=settings.eval_model,
        input=prompt,
        response_format=InterviewScorecard.model_json_schema(),
    )
    raw = json.loads(interaction.output_text)
    return InterviewScorecard.model_validate(raw), settings.eval_model
