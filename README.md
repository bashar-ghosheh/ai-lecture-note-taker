# AI Lecture Note-Taker

Real-time lecture transcription, Arabic-to-English bilingual translation, and post-lecture AI study pack generator built for university lectures where instructors speak Arabic mixed with English technical terminology.

## Why This Project

Standard transcription and translation tools either mangle Arabic-English code-switching or translate English engineering terms back into awkward Arabic phrases. This project records lectures directly from a phone browser in short chunks, buffers audio offline when classroom Wi-Fi drops, transcribes and translates each chunk while preserving technical vocabulary, and generates structured bilingual study materials once the lecture ends.

## Architecture

```mermaid
flowchart LR
    Phone[Mobile PWA: MediaRecorder 12s chunks + IndexedDB + WakeLock] -->|POST /api/lectures/:id/chunks| API[FastAPI Backend + SQLite]
    API --> STT[Groq Whisper whisper-large-v3-turbo]
    STT --> Trans[Qwen Translation preserving EN terms]
    Trans --> SSE[SSE Broadcaster /api/lectures/:id/events]
    SSE --> Phone
    API -->|POST /api/lectures/:id/finish| Study[Bilingual Study Pack Synthesis]
```

## Tech Stack

- **Backend:** Python, FastAPI, Uvicorn, SQLAlchemy, SQLite, Pydantic Settings, HTTPX, Server-Sent Events (SSE)
- **Frontend:** Vanilla JavaScript Progressive Web App (`frontend/`), MediaRecorder API (12 s chunking), IndexedDB offline upload queue (`storage.js`), Screen WakeLock API, Service Worker (`sw.js`)
- **AI Models (via Groq API):** `whisper-large-v3-turbo` for speech-to-text, `qwen/qwen3.8-27b` for bilingual translation and key-point extraction, `openai/gpt-oss-120b` for study pack synthesis (all configurable via `.env`)
- **Evaluation Harness:** Provider benchmarking scripts under `evaluation/` (`benchmark_transcription.py`, `benchmark_translation.py`)

## Implementation Status

| Stage | Scope | Status |
| --- | --- | --- |
| Stage 0 | STT & translation provider benchmark harness (`evaluation/`) | Implemented |
| Stage 1 | FastAPI backend, SQLite storage, chunk ingestion pipeline, SSE streaming, chunk simulation test | Implemented |
| Stage 2 | Mobile PWA with 12 s MediaRecorder chunking, IndexedDB offline buffering, WakeLock, live SSE view | Implemented |
| Stage 3 | Arabic-English translation pipeline preserving technical terms + synchronized bilingual UI | Implemented |
| Stage 4 | Always-on Raspberry Pi + Tailscale deployment | In progress |
| Stage 5 | Post-lecture bilingual study pack generation (`GET /api/lectures/{id}/study-pack`) | Implemented |

> **Repository note:** `backend/app/models.py` is currently excluded by `.gitignore` and not committed in this repository, so running the backend from a fresh clone requires providing the SQLAlchemy ORM model definitions referenced by `backend/app/routers/` and `backend/app/services/`.

## API Endpoints

- `GET /api/health` — service health, active STT model, and Groq API configuration status
- `GET/POST /api/courses`, `GET/DELETE /api/courses/{course_id}` — course management and domain vocabulary prompts
- `GET/POST /api/lectures`, `GET /api/lectures/{lecture_id}` — lecture lifecycle and stored bilingual segments
- `POST /api/lectures/{lecture_id}/chunks` — upload 12 s audio chunk into the STT + translation pipeline
- `GET /api/lectures/{lecture_id}/events` — live Server-Sent Events stream for transcripts and translations
- `POST /api/lectures/{lecture_id}/finish` — finalize lecture and trigger study pack generation
- `GET /api/lectures/{lecture_id}/study-pack` — fetch generated bilingual summary, glossary, and study questions

## Setup and Run

### Backend & PWA

```bash
git clone https://github.com/bashar-ghosheh/ai-lecture-note-taker.git
cd ai-lecture-note-taker
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
```

Set `GROQ_API_KEY` and `CORS_ORIGINS` in `.env`, then start the server:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

Open `http://localhost:8000` for the PWA frontend or `http://localhost:8000/docs` for the OpenAPI docs. To run the chunk-ingestion simulation test against a running server:

```bash
python backend/tests/simulate_chunks.py
```

### Stage 0 Evaluation Benchmarks

See [evaluation/README.md](evaluation/README.md) for instructions on installing root `requirements.txt` and comparing Groq, Gemini, Deepgram, and OpenAI models on sample lecture audio.

## What I Learned

- Designing a resilient mobile audio capture flow requires separating local chunk persistence (IndexedDB) from network upload retries and holding a Screen WakeLock so mobile browsers do not kill recording mid-lecture.
- Streaming partial results over SSE keeps client state simple compared to WebSockets when communication is unidirectional (server-to-browser transcript updates paired with standard HTTP chunk uploads).
- Passing course-specific vocabulary prompts into Whisper significantly reduces transcription errors on English computer-engineering acronyms embedded inside Arabic speech.

## License

[MIT](LICENSE)
