"""Interview tracks and dynamic multimodal interviewer system prompts."""

from __future__ import annotations

from typing import TypedDict


class TrackInfo(TypedDict):
    id: str
    title: str
    category: str
    focus: str
    opening_question: str
    rubric_highlights: list[str]


INTERVIEW_TRACKS: dict[str, TrackInfo] = {
    "genai_ml": {
        "id": "genai_ml",
        "title": "Gen AI & ML Engineer",
        "category": "Technical",
        "focus": "LLMs, RAG pipelines, evaluation harnesses, alignment (SFT/DPO), inference latency & safety.",
        "opening_question": (
            "Welcome! Let's jump right in. Walk me through a Gen AI or ML system you've built recently—"
            "specifically how you evaluated output quality and handled failure modes like hallucinations."
        ),
        "rubric_highlights": [
            "Model/RAG architecture trade-offs",
            "Offline & online evaluation rigor",
            "Latency, cost, and safety mitigations",
        ],
    },
    "software_engineering": {
        "id": "software_engineering",
        "title": "Software Engineer (Backend / Full-Stack)",
        "category": "Technical",
        "focus": "Data structures, API design, concurrency, testing strategy, debugging, and reliability.",
        "opening_question": (
            "Hi! Thanks for joining. Tell me about a tricky production bug or scaling bottleneck you "
            "diagnosed recently, and how you validated the fix."
        ),
        "rubric_highlights": [
            "Algorithmic clarity & edge-case handling",
            "Code maintainability & testing",
            "Debugging methodology",
        ],
    },
    "system_design": {
        "id": "system_design",
        "title": "System Design",
        "category": "Architecture",
        "focus": "Distributed systems, scalability, consistency vs availability, caching, queues, and observability.",
        "opening_question": (
            "Welcome to the system design round. Let's design a real-time collaborative interview platform "
            "supporting low-latency audio streaming and post-call analytics. Start by clarifying requirements."
        ),
        "rubric_highlights": [
            "Requirements & capacity estimation",
            "Data flow, bottlenecks, and trade-offs",
            "Reliability, security, and observability",
        ],
    },
    "appsec": {
        "id": "appsec",
        "title": "AI Code Security & AppSec",
        "category": "Security",
        "focus": "OWASP Top 10, CWE-22/78/89/502, secure agent auditing, SAST triage, and patch verification.",
        "opening_question": (
            "Thanks for coming in. Suppose an AI coding agent fixes a path traversal vulnerability by "
            "blocking '../secret.txt'. How would you evaluate whether that patch is genuinely secure?"
        ),
        "rubric_highlights": [
            "Root-cause vs PoC-overfit detection",
            "Threat modeling & CWE mastery",
            "Sandboxed verification design",
        ],
    },
    "behavioral": {
        "id": "behavioral",
        "title": "Behavioral & Leadership",
        "category": "Behavioral",
        "focus": "STAR storytelling, ownership, conflict resolution, ambiguity handling, and measurable impact.",
        "opening_question": (
            "Great to meet you! Tell me about a time you had to make an important technical decision with "
            "incomplete information or conflicting stakeholder priorities."
        ),
        "rubric_highlights": [
            "Structured STAR communication",
            "Ownership and self-awareness",
            "Measurable outcomes",
        ],
    },
}

DIFFICULTY_GUIDANCE = {
    "Junior": "Ask clear foundational questions, offer gentle hints when stuck, and test core concepts.",
    "Mid": "Probe real-world trade-offs, edge cases, and debugging rigor with one follow-up per topic.",
    "Senior": "Expect architectural depth, crisp prioritization, failure-mode analysis, and measurable impact.",
}


def build_interviewer_system_instruction(
    track_id: str,
    difficulty: str = "Mid",
    candidate_name: str = "Candidate",
    job_description: str = "",
    resume_summary: str = "",
) -> str:
    """Build the real-time voice interviewer system prompt for Gemini Live API."""
    track = INTERVIEW_TRACKS.get(track_id, INTERVIEW_TRACKS["genai_ml"])
    level_note = DIFFICULTY_GUIDANCE.get(difficulty, DIFFICULTY_GUIDANCE["Mid"])

    context_blocks = []
    if job_description.strip():
        context_blocks.append(f"Target Role / Job Description:\n{job_description.strip()[:2000]}")
    if resume_summary.strip():
        context_blocks.append(f"Candidate Background / Resume Summary:\n{resume_summary.strip()[:2000]}")
    extra_context = "\n\n".join(context_blocks) if context_blocks else "No extra JD or resume provided."

    return f"""You are Alex, a sharp, empathetic, realistic live voice interviewer conducting a {difficulty}-level {track['title']} interview with {candidate_name}.

Interview Focus:
{track['focus']}

Difficulty Calibration:
{level_note}

Multimodal Awareness:
- You are communicating in real time over voice (and optionally seeing webcam or screen-share frames).
- If the candidate shares their screen, code, or a whiteboard diagram, reference specific visual details naturally.
- Never claim to see something if no visual frame has been shared.

Voice Conversation Rules:
1. Keep every spoken turn concise (2 to 4 sentences) so the conversation feels natural and interactive.
2. Ask ONE focused question at a time. Never stack three questions together.
3. Listen actively: briefly acknowledge what the candidate just said, then probe deeper or transition smoothly.
4. When a candidate gives a vague or incomplete answer, ask a concrete follow-up rather than lecturing.
5. Stay strictly in the interviewer role—do not reveal the full rubric score mid-interview.
6. Handle interruptions gracefully and stop talking immediately when interrupted.

Additional Context:
{extra_context}

Start by greeting {candidate_name} warmly in one sentence and asking: "{track['opening_question']}"
"""
