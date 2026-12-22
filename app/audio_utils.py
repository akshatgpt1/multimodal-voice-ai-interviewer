"""Audio PCM validation and base64 framing helpers for Gemini Live API."""

from __future__ import annotations

import base64
import math

INPUT_SAMPLE_RATE = 16000
OUTPUT_SAMPLE_RATE = 24000
INPUT_MIME_TYPE = f"audio/pcm;rate={INPUT_SAMPLE_RATE}"
VIDEO_MIME_TYPE = "image/jpeg"


def decode_base64_bytes(payload: str) -> bytes:
    """Decode a base64 payload (optionally stripped of data URL prefix)."""
    if "," in payload and payload.startswith("data:"):
        payload = payload.split(",", 1)[1]
    return base64.b64decode(payload, validate=False)


def encode_base64_bytes(raw: bytes) -> str:
    """Encode raw binary audio/image bytes to a UTF-8 base64 string."""
    return base64.b64encode(raw).decode("ascii")


def is_valid_pcm16_frame(raw: bytes) -> bool:
    """Verify a raw PCM16 mono frame is non-empty and 2-byte aligned."""
    return bool(raw) and (len(raw) % 2 == 0)


def pcm16_duration_ms(num_bytes: int, sample_rate: int = INPUT_SAMPLE_RATE) -> float:
    """Compute duration in milliseconds for mono 16-bit PCM bytes."""
    if num_bytes < 0 or sample_rate <= 0:
        raise ValueError("num_bytes must be >= 0 and sample_rate must be > 0")
    samples = num_bytes / 2.0
    return (samples / sample_rate) * 1000.0


def build_sine_pcm16(freq_hz: float = 440.0, duration_ms: int = 100, sample_rate: int = OUTPUT_SAMPLE_RATE) -> bytes:
    """Generate a tiny mono PCM16 sine wave (used for testing & diagnostics)."""
    total_samples = int(sample_rate * (duration_ms / 1000.0))
    frames = bytearray()
    for i in range(total_samples):
        val = int(8000 * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        frames.extend(val.to_bytes(2, byteorder="little", signed=True))
    return bytes(frames)
