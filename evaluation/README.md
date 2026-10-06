# Stage 0: Transcription & Translation Validation

The core hypothesis that can sink the project is:
> **Can candidate cloud speech-to-text models accurately transcribe university lectures where the professor speaks Arabic (dialect or MSA) mixed with English technical terms, with low latency and affordable cost?**

## Candidate Speech-to-Text Providers

| Provider | Model | Est. Cost / Hour | Target Strengths |
|---|---|---|---|
| **Groq Cloud** | `whisper-large-v3` / `whisper-large-v3-turbo` | **~$0.04 - $0.11 / hr** | Sub-second latency (10x-20x real-time), OpenAI API format |
| **Google Gemini** | `gemini-1.5-flash` / `gemini-2.0-flash` | **~$0.07 / hr** | Direct multimodal audio input with prompt instructions on Arabic dialects & English jargon |
| **Deepgram** | `nova-2` / `nova-3` | **~$0.26 / hr** | Engineered for streaming, fast chunk processing, multilingual |
| **OpenAI** | `whisper-1` | **~$0.36 / hr** | Baseline Whisper Large quality |

## Candidate Translation Models

We test live segment translation using models instructed to:
1. Translate Arabic explanation to English.
2. Keep embedded English technical terms in English (no awkward Arabic transliteration or re-translation).
3. Pass through purely English segments unchanged.

Candidates:
- **Groq Llama 3.3 70B Versatile** (ultra-fast, near-zero cost)
- **Google Gemini 1.5 Flash** (high contextual fluency)
- **OpenAI GPT-4o-mini** (reliable, fast)

---

## How to Run Stage 0

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure API Keys
Copy `.env.example` to `.env` and fill in whichever API keys you have:
```bash
cp .env.example .env
```
*(You only need to supply keys for the providers you want to test; others will be skipped automatically).*

### 3. Add a Real Lecture Audio Clip
Drop a 15-second to 2-minute audio clip from one of your lectures into:
```
evaluation/samples/lecture_sample.mp3   (or .m4a, .wav, .webm)
```

### 4. Run Speech-to-Text Benchmark
```bash
python evaluation/benchmark_transcription.py
```
Or specify a custom audio file and custom context prompt:
```bash
python evaluation/benchmark_transcription.py --audio path/to/clip.m4a --prompt "محاضرة هياكل بيانات وخوارزميات: trees, graphs, sorting"
```

The script will:
- Send the audio to all configured providers.
- Measure latency (seconds).
- Compare segment counts and output text.
- Save a structured JSON report and Markdown summary in `evaluation/results/`.

### 5. Run Translation Benchmark
Test how well LLMs handle Arabic lectures with English technical terms:
```bash
python evaluation/benchmark_translation.py
```

The benchmark also runs Groq `qwen/qwen3.8-27b` for ASR correction plus English translation. Supply course context with `--course` and `--glossary`, for example:

```bash
python evaluation/benchmark_translation.py --course "Computer Architecture" --glossary "MIPS, ARM, Assembly, Registers, Memory"
```
Or test a custom spoken phrase:
```bash
python evaluation/benchmark_translation.py --text "الـ binary search بيحتاج الـ array تكون sorted الأول عشان نقدر نحسب الـ mid"
```
