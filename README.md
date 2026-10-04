# AI Lecture Note-Taker

## Overview

A reliable, real-time lecture transcription and bilingual translation pipeline designed for university lectures where professors speak Arabic mixed with English technical terms.

```
Professor speaks
      ↓
📱 Phone (microphone, on desk/seat, PWA)
      ↓  short audio chunks (10–15s, local buffer on drop)
☁️ Server on Raspberry Pi 4B (FastAPI, SQLite, 24/7)
      ↓  audio → cloud transcription API
📝 Live transcript (Arabic + English, as spoken)
      ↓  segments → AI translation step
🌐 English translation alongside every Arabic segment
      ↓
📚 Stored lecture: timestamped, bilingual, searchable
```

## System Architecture

- **Capture (Client)**: PWA web app running on phone browser, records mic via MediaRecorder in 10-15 second chunks, buffers offline on network drops, uploads over secure private network (e.g. Tailscale / WireGuard).
- **Backend (Raspberry Pi 4B / Dev Machine)**: Python FastAPI orchestrator. Receives audio chunks, sends to Cloud Speech-to-Text, streams back timestamped segments, triggers translation, and persists to SQLite.
- **Transcription Service**: Cloud STT API (evaluated in Stage 0 for Arabic dialect / MSA + English code-switching accuracy, latency, and cost).
- **Translation Service**: LLM/cloud translator preserving technical English terms while translating Arabic explanations.
- **Post-Lecture AI Pass**: Full-text summary, key takeaways, bilingual technical glossary, and study questions.

## Project Roadmap

| Stage | Goal | Status |
|---|---|---|
| **Stage 0** | Benchmark candidate STT APIs against real Arabic/English lecture audio | 🔄 In Progress |
| **Stage 1** | Backend MVP (FastAPI): chunk ingestion, STT pipeline, SQLite storage | ⏳ Pending |
| **Stage 2** | Mobile PWA: audio recording, offline buffering, live transcript view | ⏳ Pending |
| **Stage 3** | Translation pipeline integration & synchronized bilingual display | ⏳ Pending |
| **Stage 4** | Raspberry Pi deployment & secure private networking (Tailscale) | ⏳ Pending |
| **Stage 5** | Post-lecture AI synthesis: summaries, glossary, practice questions, search | ⏳ Pending |

## Database Schema (SQLite)

- **`lectures`**: `id`, `course`, `title`, `created_at`, `ended_at`
- **`segments`**: `id`, `lecture_id`, `chunk_index`, `start_time`, `end_time`, `language`, `original_text`, `english_text`, `created_at`
