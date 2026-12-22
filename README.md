# Multimodal Voice-Based AI Interviewer

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Gemini Live API](https://img.shields.io/badge/Voice%20%26%20Vision-Gemini%203.8%20Live-4285F4?logo=google&logoColor=white)](https://ai.google.dev/)
[![Interactions API](https://img.shields.io/badge/Evaluator-Gemini%204%20Hydrogen-8E75B2?logo=google&logoColor=white)](https://ai.google.dev/)
[![Docker](https://img.shields.io/badge/Runtime-Docker-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)

A real-time **multimodal voice and vision mock-interview platform** powered by **Google Gemini 3.8 Live API** (`google-genai >= 3.5.0`) and **FastAPI WebSockets**. Candidates speak naturally with an AI interviewer, optionally share their webcam or screen/whiteboard at 1 FPS, interrupt (barge-in) mid-sentence, and receive a structured, rubric-grounded evaluation scorecard powered by **Gemini 4 Hydrogen** at the end of the session.

> **Runs With or Without an API Key:** When `GEMINI_API_KEY` is configured, the app connects directly to **`gemini-3.8-live`** for low-latency bidirectional audio/vision and **`gemini-4-hydrogen`** for structured JSON evaluations. Without an API key, it runs seamlessly in interactive **Demo Mode** so anyone can explore the full interview, transcript, scorecard, and history workflow locally.

---

## Architecture

```mermaid
flowchart LR
    subgraph Browser["Browser Client (Zero-Build Web UI)"]
        MIC["Microphone<br/>16kHz PCM16"]
        CAM["Webcam / Screen Share<br/>JPEG @ 1 FPS"]
        SPK["Speaker Playback<br/>24kHz PCM + Barge-In"]
        UI["Live Dual Transcript<br/>& Scorecard Dashboard"]
    end

    subgraph Server["FastAPI Backend"]
        WS["WebSocket Bridge<br/>app/live_bridge.py"]
        API["REST API & Exports<br/>app/main.py"]
        EVAL["Structured Evaluator<br/>app/evaluator.py"]
        DB[("SQLite<br/>interviews.db")]
    end

    subgraph Gemini["Google Gemini API (google-genai)"]
        LIVE["gemini-3.8-live<br/>Real-Time Audio & Vision"]
        HYDROGEN["gemini-4-hydrogen<br/>Interactions API JSON Rubric"]
    end

    MIC --> WS
    CAM --> WS
    WS <--> LIVE
    WS --> SPK
    WS --> UI
    WS --> DB
    API --> DB
    API --> EVAL
    EVAL --> HYDROGEN
    EVAL --> DB
```

---

## Key Features

- **Low-Latency Bidirectional Voice (`gemini-3.8-live`)**: Streams raw 16 kHz mono PCM16 audio from the browser microphone and plays back 24 kHz PCM16 responses with automatic **barge-in / interruption** queue clearing.
- **Multimodal Vision Context**: Optional webcam or screen-share streaming (JPEG frames @ 1 FPS) so the interviewer can reference code, architecture diagrams, or whiteboards naturally.
- **Live Dual Transcription**: Captures real-time input (`input_audio_transcription`) and output (`output_audio_transcription`) transcripts alongside typed fallback messages.
- **5 Pre-Built Interview Tracks** (Junior / Mid / Senior):
  - **Gen AI & ML Engineer** — LLMs, RAG, evaluation harnesses, alignment, latency & safety
  - **Software Engineer (Backend / Full-Stack)** — APIs, concurrency, debugging, testing
  - **System Design** — Distributed architecture, capacity estimation, trade-offs
  - **AI Code Security & AppSec** — OWASP Top 10, CWE-22/78/89/502, patch verification
  - **Behavioral & Leadership** — STAR storytelling, ownership, conflict resolution
- **Custom JD & Resume Grounding**: Paste a target job description and resume summary to tailor every question and follow-up.
- **Structured Post-Interview Scorecard (`gemini-4-hydrogen`)**: Generates a Pydantic-validated JSON rubric scoring *Technical Accuracy*, *Problem Solving & Depth*, *Communication Clarity*, and *Role Alignment* (1–5 scale with transcript evidence), plus Strengths, Improvement Areas, Recommended Study Topics, and a Hiring Recommendation.
- **Session History & Exports**: Local SQLite persistence (`interviews.db`) with one-click **Markdown** and **JSON** report downloads.
- **Interactive Demo Mode**: Automatic offline fallback when `GEMINI_API_KEY` is omitted.

---

## Quick Start

### 1. Clone & Install

```bash
git clone https://github.com/akshatgpt1/multimodal-voice-ai-interviewer.git
cd multimodal-voice-ai-interviewer

# Create virtual environment
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment *(Optional for Demo Mode)*

```bash
cp .env.example .env
# Edit .env and set GEMINI_API_KEY=your_actual_key
```

| Variable | Default | Description |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | *(empty)* | Google Gemini API key. Omit to run in Demo Mode. |
| `LIVE_MODEL` | `gemini-3.8-live` | Real-time bidirectional voice & vision model. |
| `EVAL_MODEL` | `gemini-4-hydrogen` | Post-interview structured scorecard model. |
| `HOST` | `127.0.0.1` | Server bind host. |
| `PORT` | `8000` | Server bind port. |
| `DB_PATH` | `interviews.db` | Local SQLite database file path. |

### 3. Run the App

```bash
uvicorn app.main:app --reload
```

Open **`http://127.0.0.1:8000`** in Chrome or Edge (recommended for best Web Audio & screen-share support).

### 4. Run with Docker

```bash
docker build -t voice-ai-interviewer .
docker run --rm -p 8000:8000 --env-file .env voice-ai-interviewer
```

---

## Running Tests

```bash
pytest -v
```

`tests/test_app.py` verifies:
- PCM16 frame validation, duration calculation, and base64 data-URL framing
- Dynamic interviewer system prompt assembly with track/difficulty/JD/resume context
- SQLite persistence lifecycle and Markdown report generation
- FastAPI REST endpoints (`/api/health`, `/api/tracks`, `/api/sessions`, `/evaluate`, `/export.md`) and end-to-end WebSocket interview flow in Demo Mode

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Server status, active mode (`live` / `demo`), and configured models |
| `GET` | `/api/tracks` | Available interview tracks and opening questions |
| `POST` | `/api/sessions` | Create a new interview session |
| `GET` | `/api/sessions` | List recent interview sessions with summary scores |
| `GET` | `/api/sessions/{id}` | Fetch full session metadata, transcript, and evaluation |
| `POST` | `/api/sessions/{id}/evaluate` | End session and generate structured scorecard |
| `GET` | `/api/sessions/{id}/export.md` | Download Markdown evaluation report |
| `WS` | `/ws/interview/{id}` | Bidirectional audio (`audio`), video (`video`), text (`text`), and control (`end`) stream |

---

## Repository Structure

```text
multimodal-voice-ai-interviewer/
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI app, REST endpoints & WebSocket route
│   ├── config.py        # Environment settings loader
│   ├── prompts.py       # Interview tracks & dynamic system instructions
│   ├── live_bridge.py   # Bidirectional Gemini 3.8 Live & Demo WebSocket bridges
│   ├── evaluator.py     # Pydantic rubric & Gemini 4 Hydrogen scorecard generator
│   ├── audio_utils.py   # PCM16 & base64 media framing helpers
│   └── db.py            # SQLite store for sessions, transcripts & evaluations
├── static/
│   ├── index.html       # Single-page interview studio UI
│   ├── styles.css       # Responsive dark-mode styling
│   └── app.js           # Web Audio PCM capture/playback, camera/screen & WS client
├── tests/
│   └── test_app.py      # Unit & integration tests
├── .env.example
├── .gitignore
├── Dockerfile
├── requirements.txt
└── README.md
```

---

## Author

**Akshat Gupta**  
B.Tech, Indian Institute of Technology Guwahati  
[GitHub](https://github.com/akshatgpt1) · `akshat.gupta@iitg.ac.in`
