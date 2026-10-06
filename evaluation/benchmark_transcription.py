import argparse
import base64
import json
import mimetypes
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

try:
    from tabulate import tabulate
except ImportError:
    def tabulate(rows, headers, tablefmt="github"):
        header_line = " | ".join(str(h) for h in headers)
        sep_line = " | ".join("---" for _ in headers)
        body = [" | ".join(str(c) for c in row) for row in rows]
        return "\n".join([header_line, sep_line] + body)
SAMPLES_DIR = BASE_DIR / "evaluation" / "samples"
RESULTS_DIR = BASE_DIR / "evaluation" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


class STTBenchmark:
    def __init__(
        self,
        audio_path: Path,
        prompt: Optional[str] = None,
        language: str = "ar",
        course_name: str = "University lecture",
        glossary: str = "none yet",
    ):
        self.audio_path = audio_path
        self.language = language
        self.course_name = course_name
        self.glossary = glossary
        self.prompt = prompt or (
            "محاضرة جامعية باللغة العربية مع مصطلحات تقنية هندسية وحاسوبية باللغة الإنجليزية "
            "(Computer Science, Data Structures, Algorithms, CPU, Memory, Operating Systems)."
        )
        self.results: List[Dict[str, Any]] = []

    def _get_mime_type(self) -> str:
        mime, _ = mimetypes.guess_type(str(self.audio_path))
        if mime:
            return mime
        ext = self.audio_path.suffix.lower()
        if ext in [".m4a", ".mp4"]:
            return "audio/mp4"
        elif ext == ".mp3":
            return "audio/mpeg"
        elif ext == ".wav":
            return "audio/wav"
        elif ext == ".webm":
            return "audio/webm"
        elif ext == ".ogg":
            return "audio/ogg"
        return "application/octet-stream"

    def benchmark_groq(self, model_name: str = "whisper-large-v3"):
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            print(f"[SKIP] Groq ({model_name}): GROQ_API_KEY not set.")
            return

        print(f"--> Running Groq ({model_name})...")
        url = "https://api.groq.com/openai/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {api_key}"}

        start_time = time.time()
        try:
            with open(self.audio_path, "rb") as f:
                files = {"file": (self.audio_path.name, f, self._get_mime_type())}
                data = {
                    "model": model_name,
                    "response_format": "verbose_json",
                    "language": self.language,
                    "temperature": "0",
                    "prompt": self.prompt,
                }
                resp = requests.post(url, headers=headers, files=files, data=data, timeout=120)

            elapsed = round(time.time() - start_time, 2)
            if resp.status_code == 200:
                body = resp.json()
                text = body.get("text", "").strip()
                segments = body.get("segments", [])
                encoding_warning = self._encoding_warning(text)
                # Run the correction/translation pass once on the selected
                # turbo transcript; running it for both Whisper candidates can
                # exceed Qwen's output-token-per-minute limit.
                correction_translation = (
                    self._correct_and_translate(segments)
                    if "turbo" in model_name
                    else None
                )
                self.results.append({
                    "provider": f"Groq ({model_name})",
                    "latency_sec": elapsed,
                    "status": "Success",
                    "segment_count": len(segments),
                    "text": text,
                    "segments": segments,
                    "encoding_warning": encoding_warning,
                    "correction_translation": correction_translation,
                    "cost_per_hr": "$0.111 / hr" if "turbo" not in model_name else "$0.04 / hr",
                })
                print(f"    [OK] Finished in {elapsed}s. Segments: {len(segments)}")
            else:
                self.results.append({
                    "provider": f"Groq ({model_name})",
                    "latency_sec": elapsed,
                    "status": f"HTTP {resp.status_code}: {resp.text[:100]}",
                    "segment_count": 0,
                    "text": "",
                    "segments": [],
                    "cost_per_hr": "N/A",
                })
                print(f"    [FAIL] HTTP {resp.status_code}: {resp.text[:150]}")
        except Exception as e:
            elapsed = round(time.time() - start_time, 2)
            self.results.append({
                "provider": f"Groq ({model_name})",
                "latency_sec": elapsed,
                "status": f"Error: {str(e)}",
                "segment_count": 0,
                "text": "",
                "segments": [],
                "cost_per_hr": "N/A",
            })
            print(f"    [ERROR] {e}")

    def benchmark_openai(self, model_name: str = "whisper-1"):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            print(f"[SKIP] OpenAI ({model_name}): OPENAI_API_KEY not set.")
            return

        print(f"--> Running OpenAI ({model_name})...")
        url = "https://api.openai.com/v1/audio/transcriptions"
        headers = {"Authorization": f"Bearer {api_key}"}

        start_time = time.time()
        try:
            with open(self.audio_path, "rb") as f:
                files = {"file": (self.audio_path.name, f, self._get_mime_type())}
                data = {
                    "model": model_name,
                    "response_format": "verbose_json",
                    "language": self.language,
                    "temperature": "0",
                    "prompt": self.prompt,
                }
                resp = requests.post(url, headers=headers, files=files, data=data, timeout=120)

            elapsed = round(time.time() - start_time, 2)
            if resp.status_code == 200:
                body = resp.json()
                text = body.get("text", "").strip()
                segments = body.get("segments", [])
                self.results.append({
                    "provider": f"OpenAI ({model_name})",
                    "latency_sec": elapsed,
                    "status": "Success",
                    "segment_count": len(segments),
                    "text": text,
                    "segments": segments,
                    "cost_per_hr": "$0.36 / hr ($0.006/min)",
                })
                print(f"    [OK] Finished in {elapsed}s. Segments: {len(segments)}")
            else:
                self.results.append({
                    "provider": f"OpenAI ({model_name})",
                    "latency_sec": elapsed,
                    "status": f"HTTP {resp.status_code}: {resp.text[:100]}",
                    "segment_count": 0,
                    "text": "",
                    "segments": [],
                    "cost_per_hr": "N/A",
                })
                print(f"    [FAIL] HTTP {resp.status_code}: {resp.text[:150]}")
        except Exception as e:
            elapsed = round(time.time() - start_time, 2)
            self.results.append({
                "provider": f"OpenAI ({model_name})",
                "latency_sec": elapsed,
                "status": f"Error: {str(e)}",
                "segment_count": 0,
                "text": "",
                "segments": [],
                "cost_per_hr": "N/A",
            })
            print(f"    [ERROR] {e}")

    def benchmark_deepgram(self, model_name: str = "nova-2"):
        api_key = os.getenv("DEEPGRAM_API_KEY")
        if not api_key:
            print(f"[SKIP] Deepgram ({model_name}): DEEPGRAM_API_KEY not set.")
            return

        print(f"--> Running Deepgram ({model_name})...")
        url = (
            f"https://api.deepgram.com/v1/listen?model={model_name}"
            f"&smart_format=true&detect_language=true"
        )
        headers = {
            "Authorization": f"Token {api_key}",
            "Content-Type": self._get_mime_type(),
        }

        start_time = time.time()
        try:
            with open(self.audio_path, "rb") as f:
                audio_bytes = f.read()

            resp = requests.post(url, headers=headers, data=audio_bytes, timeout=120)
            elapsed = round(time.time() - start_time, 2)
            if resp.status_code == 200:
                body = resp.json()
                channels = body.get("results", {}).get("channels", [])
                text = ""
                paragraphs = []
                if channels:
                    alt = channels[0].get("alternatives", [{}])[0]
                    text = alt.get("transcript", "").strip()
                    paragraphs = alt.get("paragraphs", {}).get("paragraphs", [])

                self.results.append({
                    "provider": f"Deepgram ({model_name})",
                    "latency_sec": elapsed,
                    "status": "Success",
                    "segment_count": len(paragraphs),
                    "text": text,
                    "segments": paragraphs,
                    "cost_per_hr": "~$0.26 / hr ($0.0043/min)",
                })
                print(f"    [OK] Finished in {elapsed}s.")
            else:
                self.results.append({
                    "provider": f"Deepgram ({model_name})",
                    "latency_sec": elapsed,
                    "status": f"HTTP {resp.status_code}: {resp.text[:100]}",
                    "segment_count": 0,
                    "text": "",
                    "segments": [],
                    "cost_per_hr": "N/A",
                })
                print(f"    [FAIL] HTTP {resp.status_code}: {resp.text[:150]}")
        except Exception as e:
            elapsed = round(time.time() - start_time, 2)
            self.results.append({
                "provider": f"Deepgram ({model_name})",
                "latency_sec": elapsed,
                "status": f"Error: {str(e)}",
                "segment_count": 0,
                "text": "",
                "segments": [],
                "cost_per_hr": "N/A",
            })
            print(f"    [ERROR] {e}")

    def benchmark_gemini(self, model_name: str = "gemini-1.5-flash"):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            print(f"[SKIP] Gemini ({model_name}): GEMINI_API_KEY not set.")
            return

        print(f"--> Running Gemini ({model_name})...")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
        headers = {"Content-Type": "application/json"}

        start_time = time.time()
        try:
            with open(self.audio_path, "rb") as f:
                b64_audio = base64.b64encode(f.read()).decode("utf-8")

            system_instruction = (
                "You are an expert audio transcription assistant specialized in university lectures where professors "
                "speak Arabic (dialects or MSA) mixed with English technical terms. "
                "Transcribe the audio verbatim into timestamped segments. "
                "Keep English technical terms in English (Latin alphabet) and Arabic words in Arabic script. "
                "Output a valid JSON array of objects with keys: 'start' (float seconds or mm:ss), 'end', and 'text'."
            )

            payload = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": system_instruction},
                            {
                                "inline_data": {
                                    "mime_type": self._get_mime_type(),
                                    "data": b64_audio,
                                }
                            },
                        ],
                    }
                ],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            }

            resp = requests.post(url, headers=headers, json=payload, timeout=120)
            elapsed = round(time.time() - start_time, 2)
            if resp.status_code == 200:
                body = resp.json()
                raw_text = (
                    body.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                try:
                    parsed_segments = json.loads(raw_text)
                    full_text = " ".join([seg.get("text", "") for seg in parsed_segments])
                except Exception:
                    parsed_segments = []
                    full_text = raw_text

                self.results.append({
                    "provider": f"Google ({model_name})",
                    "latency_sec": elapsed,
                    "status": "Success",
                    "segment_count": len(parsed_segments),
                    "text": full_text,
                    "segments": parsed_segments,
                    "cost_per_hr": "~$0.07 / hr ($0.00002/sec)",
                })
                print(f"    [OK] Finished in {elapsed}s.")
            else:
                self.results.append({
                    "provider": f"Google ({model_name})",
                    "latency_sec": elapsed,
                    "status": f"HTTP {resp.status_code}: {resp.text[:100]}",
                    "segment_count": 0,
                    "text": "",
                    "segments": [],
                    "cost_per_hr": "N/A",
                })
                print(f"    [FAIL] HTTP {resp.status_code}: {resp.text[:150]}")
        except Exception as e:
            elapsed = round(time.time() - start_time, 2)
            self.results.append({
                "provider": f"Google ({model_name})",
                "latency_sec": elapsed,
                "status": f"Error: {str(e)}",
                "segment_count": 0,
                "text": "",
                "segments": [],
                "cost_per_hr": "N/A",
            })
            print(f"    [ERROR] {e}")

    def run_all(self):
        print(f"\n==================================================")
        print(f"Evaluating candidate STT models on: {self.audio_path.name}")
        print(f"Audio file size: {round(self.audio_path.stat().st_size / 1024, 1)} KB")
        print(f"==================================================\n")

        self.benchmark_groq("whisper-large-v3")
        self.benchmark_groq("whisper-large-v3-turbo")

        self.generate_reports()

    def generate_reports(self):
        if not self.results:
            print("\nNo benchmarks succeeded. Please check your API keys in .env.")
            return

        # Terminal Summary Table
        table_rows = []
        for r in self.results:
            text_preview = (r["text"][:80] + "...") if len(r["text"]) > 80 else r["text"]
            table_rows.append([
                r["provider"],
                r["status"],
                f"{r['latency_sec']}s",
                r["segment_count"],
                r["cost_per_hr"],
                text_preview,
            ])

        print("\n" + "=" * 60)
        print("STAGE 0 BENCHMARK SUMMARY")
        print("=" * 60)
        print(
            tabulate(
                table_rows,
                headers=["Provider / Model", "Status", "Latency", "Segments", "Cost/Hour", "Text Preview"],
                tablefmt="github",
            )
        )

        # Save Detailed JSON Report
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        json_file = RESULTS_DIR / f"benchmark_{self.audio_path.stem}_{timestamp}.json"
        with open(json_file, "w", encoding="utf-8") as f:
            json.dump({
                "audio_file": str(self.audio_path.name),
                "timestamp": timestamp,
                "prompt_used": self.prompt,
                "results": self.results,
            }, f, ensure_ascii=False, indent=2)

        # Save Markdown Report
        md_file = RESULTS_DIR / f"benchmark_{self.audio_path.stem}_{timestamp}.md"
        with open(md_file, "w", encoding="utf-8") as f:
            f.write(f"# Stage 0 STT Benchmark: {self.audio_path.name}\n\n")
            f.write(f"- **Evaluated at**: {timestamp}\n")
            f.write(f"- **File size**: {round(self.audio_path.stat().st_size / 1024, 1)} KB\n")
            f.write(f"- **Conditioning Prompt**: `{self.prompt}`\n\n")
            f.write("## Overview Metrics\n\n")
            f.write(tabulate(
                table_rows,
                headers=["Provider / Model", "Status", "Latency", "Segments", "Cost/Hour", "Text Preview"],
                tablefmt="github",
            ))
            f.write("\n\n## Full Transcripts Side-by-Side\n\n")
            for r in self.results:
                f.write(f"### {r['provider']}\n")
                f.write(f"- **Status**: {r['status']}\n")
                f.write(f"- **Latency**: {r['latency_sec']}s\n")
                f.write(f"- **Cost**: {r['cost_per_hr']}\n\n")
                f.write(f"```text\n{r['text']}\n```\n\n")
                correction_translation = r.get("correction_translation")
                if correction_translation:
                    f.write("## Corrected + English Translation\n\n")
                    if "segments" in correction_translation:
                        for segment in correction_translation["segments"]:
                            f.write(
                                f"- **{segment['id']}** corrected: {segment['corrected']}\n"
                                f"  - English: {segment['english']}\n"
                            )
                    else:
                        f.write(f"- Error: {correction_translation.get('error', 'unknown error')}\n")
                    f.write("\n")

        print(f"\n[Saved] Detailed JSON report: {json_file}")
        print(f"[Saved] Detailed Markdown report: {md_file}")

    @staticmethod
    def _encoding_warning(text: str) -> Optional[str]:
        """Detect common UTF-8/Latin-1 mojibake in saved API output."""
        markers = ("Ã", "Â", "â", "Ø", "Ù", "�")
        if any(marker in text for marker in markers):
            return (
                "Possible encoding corruption detected. The API response contains "
                "UTF-8/Latin-1 mojibake markers; inspect the raw response before translation."
            )
        return None

    def _correct_and_translate(self, segments: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Run Qwen correction + English translation on the Whisper segments."""
        try:
            from benchmark_translation import correct_and_translate_with_groq

            input_segments = [
                {
                    "id": segment.get("id", index),
                    "ts": f"{segment.get('start', 0):.2f}-{segment.get('end', 0):.2f}",
                    "text": segment.get("text", "").strip(),
                }
                for index, segment in enumerate(segments)
            ]
            if not input_segments:
                return None
            return correct_and_translate_with_groq(
                input_segments,
                course_name=self.course_name,
                glossary=self.glossary,
            )
        except Exception as exc:
            return {"error": f"Qwen correction/translation unavailable: {exc}"}


def main():
    parser = argparse.ArgumentParser(description="Stage 0 STT Benchmarking Tool")
    parser.add_argument(
        "--audio",
        type=str,
        help="Path to lecture audio file (mp3, wav, m4a, webm). Defaults to first file in evaluation/samples/",
    )
    parser.add_argument(
        "--prompt",
        type=str,
        help="Optional prompt to condition Whisper STT models on vocabulary",
    )
    parser.add_argument(
        "--language",
        default="ar",
        help="ISO-639-1 language code for the dominant spoken language (default: ar)",
    )
    parser.add_argument("--course", default="University lecture", help="Course name supplied to Qwen")
    parser.add_argument("--glossary", default="none yet", help="Course vocabulary/term hints supplied to Qwen")
    args = parser.parse_args()

    audio_file = None
    if args.audio:
        audio_file = Path(args.audio)
    else:
        sample_files = [
            f for f in SAMPLES_DIR.glob("*") if f.is_file() and f.suffix.lower() in [".mp3", ".wav", ".m4a", ".webm", ".ogg"]
        ]
        if sample_files:
            audio_file = sample_files[0]
        else:
            print(f"No audio file specified and no samples found in {SAMPLES_DIR}.")
            print("Please drop a 15s to 2min recording into evaluation/samples/ or specify --audio <path>")
            sys.exit(1)

    if not audio_file.exists():
        print(f"Error: Audio file not found at {audio_file}")
        sys.exit(1)

    runner = STTBenchmark(
        audio_file,
        prompt=args.prompt,
        language=args.language,
        course_name=args.course,
        glossary=args.glossary,
    )
    runner.run_all()


if __name__ == "__main__":
    main()
