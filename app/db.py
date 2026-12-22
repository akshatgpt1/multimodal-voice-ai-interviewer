"""SQLite persistence layer for interview sessions, transcripts, and evaluations."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class InterviewStore:
    """Thread-safe lightweight SQLite store for interview history."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        return con

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    candidate_name TEXT NOT NULL,
                    track_id TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    job_description TEXT DEFAULT '',
                    resume_summary TEXT DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    ended_at TEXT
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS transcript_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    speaker TEXT NOT NULL,
                    text TEXT NOT NULL,
                    modality TEXT NOT NULL DEFAULT 'voice',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS evaluations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL UNIQUE,
                    overall_score REAL NOT NULL,
                    recommendation TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    evaluator_model TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                )
                """
            )

    def create_session(
        self,
        candidate_name: str,
        track_id: str,
        difficulty: str,
        mode: str,
        job_description: str = "",
        resume_summary: str = "",
    ) -> dict[str, Any]:
        session_id = uuid.uuid4().hex[:12]
        now = utc_now()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO sessions(id, candidate_name, track_id, difficulty, mode, job_description, resume_summary, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)
                """,
                (session_id, candidate_name, track_id, difficulty, mode, job_description, resume_summary, now),
            )
        return self.get_session(session_id)  # type: ignore[return-value]

    def add_turn(self, session_id: str, speaker: str, text: str, modality: str = "voice") -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO transcript_turns(session_id, speaker, text, modality, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, speaker, cleaned, modality, utc_now()),
            )

    def end_session(self, session_id: str) -> None:
        with self._connect() as con:
            con.execute(
                "UPDATE sessions SET status = 'completed', ended_at = ? WHERE id = ?",
                (utc_now(), session_id),
            )

    def save_evaluation(
        self,
        session_id: str,
        overall_score: float,
        recommendation: str,
        payload: dict[str, Any],
        evaluator_model: str,
    ) -> None:
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO evaluations(session_id, overall_score, recommendation, payload_json, evaluator_model, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    overall_score = excluded.overall_score,
                    recommendation = excluded.recommendation,
                    payload_json = excluded.payload_json,
                    evaluator_model = excluded.evaluator_model,
                    created_at = excluded.created_at
                """,
                (session_id, overall_score, recommendation, json.dumps(payload), evaluator_model, utc_now()),
            )

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if not row:
                return None
            turns = con.execute(
                "SELECT speaker, text, modality, created_at FROM transcript_turns WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
            ev = con.execute(
                "SELECT overall_score, recommendation, payload_json, evaluator_model, created_at FROM evaluations WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        data = dict(row)
        data["transcript"] = [dict(t) for t in turns]
        data["evaluation"] = None
        if ev:
            data["evaluation"] = {
                "overall_score": ev["overall_score"],
                "recommendation": ev["recommendation"],
                "evaluator_model": ev["evaluator_model"],
                "created_at": ev["created_at"],
                **json.loads(ev["payload_json"]),
            }
        return data

    def list_sessions(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                """
                SELECT s.id, s.candidate_name, s.track_id, s.difficulty, s.mode, s.status, s.created_at, s.ended_at,
                       e.overall_score, e.recommendation,
                       (SELECT COUNT(*) FROM transcript_turns t WHERE t.session_id = s.id) AS turn_count
                FROM sessions s
                LEFT JOIN evaluations e ON e.session_id = s.id
                ORDER BY s.created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
