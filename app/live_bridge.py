"""Bidirectional WebSocket bridge between the browser and Gemini 3.8 Live API."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from app.audio_utils import (
    INPUT_MIME_TYPE,
    VIDEO_MIME_TYPE,
    decode_base64_bytes,
    encode_base64_bytes,
    is_valid_pcm16_frame,
)
from app.config import Settings
from app.db import InterviewStore
from app.prompts import INTERVIEW_TRACKS, build_interviewer_system_instruction

logger = logging.getLogger(__name__)


async def _send_json(ws: WebSocket, payload: dict[str, Any]) -> None:
    await ws.send_text(json.dumps(payload))


async def run_demo_session(
    ws: WebSocket,
    store: InterviewStore,
    session_id: str,
    track_id: str,
) -> None:
    """Interactive offline demo session when GEMINI_API_KEY is not configured."""
    track = INTERVIEW_TRACKS.get(track_id, INTERVIEW_TRACKS["genai_ml"])
    demo_followups = [
        track["opening_question"],
        "That's a solid starting point. How did you measure success quantitatively, and what was the biggest failure mode you encountered?",
        "Interesting trade-off. If traffic or prompt complexity grew 10× tomorrow, which component would break first and how would you redesign it?",
        "Thanks for walking through that! What one security, safety, or evaluation guard-rail would you prioritize before shipping this to production?",
        "Great discussion—we've covered a lot of ground. Whenever you're ready, click **End & Evaluate** to generate your structured scorecard.",
    ]

    turn_idx = 0
    await _send_json(
        ws,
        {
            "type": "status",
            "mode": "demo",
            "message": "Running in Demo Mode (no GEMINI_API_KEY detected). Type or send mock answers to test the flow.",
        },
    )
    opening = demo_followups[0]
    turn_idx += 1
    store.add_turn(session_id, "interviewer", opening, modality="text")
    await _send_json(ws, {"type": "transcript", "speaker": "interviewer", "text": opening, "final": True})

    try:
        while True:
            raw_msg = await ws.receive_text()
            msg = json.loads(raw_msg)
            msg_type = msg.get("type")

            if msg_type == "text":
                user_text = str(msg.get("text", "")).strip()
                if not user_text:
                    continue
                store.add_turn(session_id, "candidate", user_text, modality="text")
                await _send_json(ws, {"type": "transcript", "speaker": "candidate", "text": user_text, "final": True})
                reply = demo_followups[min(turn_idx, len(demo_followups) - 1)]
                turn_idx += 1
                store.add_turn(session_id, "interviewer", reply, modality="text")
                await asyncio.sleep(0.35)
                await _send_json(ws, {"type": "transcript", "speaker": "interviewer", "text": reply, "final": True})
            elif msg_type == "video":
                await _send_json(ws, {"type": "vision_ack", "message": "Visual frame received (Demo Mode)."})
            elif msg_type == "end":
                break
    except WebSocketDisconnect:
        pass


async def run_live_gemini_session(
    ws: WebSocket,
    settings: Settings,
    store: InterviewStore,
    session_id: str,
    session_meta: dict[str, Any],
) -> None:
    """Bridge browser audio/video/text streams to Gemini 3.8 Live API over WebSockets."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    system_instruction = build_interviewer_system_instruction(
        track_id=session_meta["track_id"],
        difficulty=session_meta["difficulty"],
        candidate_name=session_meta["candidate_name"],
        job_description=session_meta.get("job_description", ""),
        resume_summary=session_meta.get("resume_summary", ""),
    )

    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=types.Content(parts=[types.Part(text=system_instruction)]),
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
    )

    await _send_json(
        ws,
        {
            "type": "status",
            "mode": "live",
            "model": settings.live_model,
            "message": f"Connected to {settings.live_model} (bidirectional voice + vision active).",
        },
    )

    async with client.aio.live.connect(model=settings.live_model, config=config) as live_session:
        # Kick off the interview with an immediate greeting
        await live_session.send_realtime_input(text="Please begin the interview now.")

        async def client_to_gemini() -> None:
            try:
                while True:
                    raw_msg = await ws.receive_text()
                    msg = json.loads(raw_msg)
                    msg_type = msg.get("type")

                    if msg_type == "audio":
                        pcm = decode_base64_bytes(msg["data"])
                        if is_valid_pcm16_frame(pcm):
                            await live_session.send_realtime_input(
                                audio=types.Blob(data=pcm, mime_type=INPUT_MIME_TYPE)
                            )
                    elif msg_type == "video":
                        frame = decode_base64_bytes(msg["data"])
                        if frame:
                            await live_session.send_realtime_input(
                                video=types.Blob(data=frame, mime_type=VIDEO_MIME_TYPE)
                            )
                    elif msg_type == "text":
                        text = str(msg.get("text", "")).strip()
                        if text:
                            store.add_turn(session_id, "candidate", text, modality="text")
                            await _send_json(
                                ws, {"type": "transcript", "speaker": "candidate", "text": text, "final": True}
                            )
                            await live_session.send_realtime_input(text=text)
                    elif msg_type == "end":
                        break
            except WebSocketDisconnect:
                pass

        async def gemini_to_client() -> None:
            in_buf: list[str] = []
            out_buf: list[str] = []
            try:
                async for response in live_session.receive():
                    content = response.server_content
                    if not content:
                        continue

                    if content.model_turn:
                        for part in content.model_turn.parts:
                            if part.inline_data and part.inline_data.data:
                                await _send_json(
                                    ws,
                                    {
                                        "type": "audio",
                                        "data": encode_base64_bytes(part.inline_data.data),
                                        "sample_rate": 24000,
                                    },
                                )

                    if content.input_transcription and content.input_transcription.text:
                        chunk = content.input_transcription.text
                        in_buf.append(chunk)
                        await _send_json(
                            ws, {"type": "transcript", "speaker": "candidate", "text": chunk, "final": False}
                        )

                    if content.output_transcription and content.output_transcription.text:
                        chunk = content.output_transcription.text
                        out_buf.append(chunk)
                        await _send_json(
                            ws, {"type": "transcript", "speaker": "interviewer", "text": chunk, "final": False}
                        )

                    if content.interrupted is True:
                        await _send_json(ws, {"type": "interrupted"})

                    if content.turn_complete:
                        if in_buf:
                            full_in = "".join(in_buf).strip()
                            store.add_turn(session_id, "candidate", full_in, modality="voice")
                            in_buf.clear()
                        if out_buf:
                            full_out = "".join(out_buf).strip()
                            store.add_turn(session_id, "interviewer", full_out, modality="voice")
                            out_buf.clear()
                        await _send_json(ws, {"type": "turn_complete"})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.exception("Error receiving from Gemini Live API")
                await _send_json(ws, {"type": "error", "message": str(exc)})

        sender = asyncio.create_task(client_to_gemini())
        receiver = asyncio.create_task(gemini_to_client())
        done, pending = await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in done:
            _ = task.exception()
