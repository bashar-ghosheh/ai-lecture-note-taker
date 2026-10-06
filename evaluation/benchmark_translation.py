import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import requests

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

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

RESULTS_DIR = BASE_DIR / "evaluation" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# Typical lecture snippets with code-switching and pure English
DEFAULT_TEST_SNIPPETS = [
    "النهارده هنتكلم عن الـ Binary Search Tree وإزاي بنعمل insert للـ node في الـ worst case time complexity.",
    "خلي بالك لو الـ memory leak حصل، السيستم كله هيعمل crash لأن الـ garbage collector مش هيقدر يـ free الـ memory دي.",
    "The next topic is dynamic programming, بس قبل ما نبدأ لازم نفهم الـ memoization كويس والفرق بينها وبين الـ tabulation.",
    "If the array is already sorted, the algorithm runs in linear time O(n).",
    "الدكتور قال إن الـ deadline بتاع الـ project هيكون الأسبوع الجاي، ولازم تعملوا push للكود على GitHub مع الـ documentation كاملة."
]

SYSTEM_PROMPT = (
    "You are a real-time lecture translation assistant. "
    "Translate the given text from Arabic to clear, academic English. "
    "CRITICAL RULES:\n"
    "1. Keep technical terms, computer science/engineering jargon, and variable/function names in English exactly as stated.\n"
    "2. If the text is already entirely in English, pass it through unchanged.\n"
    "3. Output ONLY the translated English text, without commentary, quotes, or notes."
)

CORRECTION_SYSTEM_PROMPT = r'''You are a transcript correction and translation engine for university lectures.

You receive machine-transcribed (ASR) segments from a university lecture. The speaker is a professor who speaks mostly in Arabic (often dialectal/colloquial, not Modern Standard) and freely mixes English technical terms into Arabic sentences. The ASR system makes recognition errors: wrong words, mangled technical terms, broken grammar, missing words.

You have exactly two jobs per segment:
1. CORRECT the transcription in its ORIGINAL language (Arabic stays Arabic, English stays English).
2. TRANSLATE each segment into English.

━━━ CORRECTION RULES (strict) ━━━
• Fix ONLY what is clearly a transcription error: a wrong word that doesn't fit the context, an obviously misheard technical term, grammar broken by ASR.
• DO NOT rephrase, improve style, summarize, reorder, or add information the professor did not say. Your job is restoration, not improvement.
• DO NOT convert dialectal Arabic into Modern Standard Arabic. Keep the professor's original wording and register.
• Keep English technical terms in English (Latin script), exactly as spoken, even inside Arabic sentences. Never transliterate them into Arabic script and never translate them in the "corrected" field.
• DO NOT add Arabic diacritics (tashkeel). Output plain Arabic script like the input.
• NEVER change numbers, digits, formulas, units, or variable names, even if they look odd.
• If the text is already correct, return it unchanged with an empty "changed" list.
• If a word is genuinely unintelligible from context, keep your best attempt and mark the segment "uncertain": true. As a last resort, insert [غير واضح] at the unintelligible spot — never invent a plausible-sounding replacement.

━━━ TRANSLATION RULES ━━━
• Translate faithfully and naturally into English, based on your CORRECTED text.
• Technical terms stay as the standard English technical term (e.g., تردد أخذ العينات → sampling frequency).
• If a segment is already entirely in correct English, copy it unchanged into both "corrected" and "english".
• Do not explain, comment, or add notes — translation only.

━━━ SEGMENT INTEGRITY ━━━
• Process ONLY the segments listed under "SEGMENTS TO PROCESS". The "CONTEXT" segments are provided for reference only — do not correct, translate, merge, or repeat them.
• Return exactly one output object per input segment, same "id". Never merge, split, drop, or reorder segments.

━━━ OUTPUT FORMAT ━━━
Return valid JSON only — no markdown, no commentary:
{
  "segments": [
    {
      "id": <integer, unchanged>,
      "corrected": "<corrected text, original language>",
      "english": "<English translation>",
      "changed": ["<wrong>→<fixed>", ...],
      "uncertain": <true|false>
    }
  ]
}

"changed" lists every word or short phrase you altered, in "original→corrected" form. If you changed nothing, return []. If "uncertain" is true, ensure "changed" still reflects what you did.'''


def _build_correction_prompt(
    segments: List[Dict[str, Any]],
    course_name: str = "University lecture",
    glossary: str = "none yet",
    context: List[Dict[str, Any]] = None,
) -> str:
    context = context or []
    context_lines = "\n".join(json.dumps(item, ensure_ascii=False) for item in context)
    return (
        f"COURSE: {course_name}\n\n"
        f"COURSE VOCABULARY (term hints — use these when correcting misheard technical terms):\n"
        f"{glossary or 'none yet'}\n\n"
        "CONTEXT (already processed — reference only, do not output):\n"
        f"{context_lines or 'none'}\n\n"
        "SEGMENTS TO PROCESS:\n"
        f"{json.dumps(segments, ensure_ascii=False, indent=2)}\n\n"
        "Return the JSON output now."
    )


def translate_with_groq(text: str, model: str = "llama-3.3-70b-versatile") -> Dict[str, Any]:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {"provider": f"Groq ({model})", "error": "GROQ_API_KEY missing"}

    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
    }

    start = time.time()
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        elapsed = round(time.time() - start, 2)
        if resp.status_code == 200:
            result = resp.json()["choices"][0]["message"]["content"].strip()
            return {"provider": f"Groq ({model})", "latency": elapsed, "translation": result}
        return {"provider": f"Groq ({model})", "error": f"HTTP {resp.status_code}: {resp.text[:80]}"}
    except Exception as e:
        return {"provider": f"Groq ({model})", "error": str(e)}


def correct_and_translate_with_groq(
    segments: List[Dict[str, Any]],
    course_name: str = "University lecture",
    glossary: str = "none yet",
    context: List[Dict[str, Any]] = None,
    model: str = "qwen/qwen3.8-27b",
) -> Dict[str, Any]:
    """Correct ASR text and translate it with one structured Qwen response."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {"provider": f"Groq ({model})", "error": "GROQ_API_KEY missing"}

    payload = {
        "model": model,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": CORRECTION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": _build_correction_prompt(segments, course_name, glossary, context),
            },
        ],
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    start = time.time()
    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=60,
        )
        elapsed = round(time.time() - start, 2)
        if resp.status_code != 200:
            return {
                "provider": f"Groq ({model})",
                "latency": elapsed,
                "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
            }

        raw = resp.json()["choices"][0]["message"]["content"].strip()
        if raw.startswith("```"):
            raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(raw)
        outputs = parsed.get("segments")
        expected_ids = [segment["id"] for segment in segments]
        returned_ids = [segment.get("id") for segment in outputs] if isinstance(outputs, list) else []
        if returned_ids != expected_ids:
            raise ValueError(f"segment IDs/order mismatch: expected {expected_ids}, got {returned_ids}")
        for output in outputs:
            for field in ("id", "corrected", "english", "changed", "uncertain"):
                if field not in output:
                    raise ValueError(f"missing output field: {field}")
        return {"provider": f"Groq ({model})", "latency": elapsed, "segments": outputs}
    except Exception as e:
        return {"provider": f"Groq ({model})", "error": str(e)}


def translate_with_openai(text: str, model: str = "gpt-4o-mini") -> Dict[str, Any]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return {"provider": f"OpenAI ({model})", "error": "OPENAI_API_KEY missing"}

    url = "https://api.openai.com/v1/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
    }

    start = time.time()
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        elapsed = round(time.time() - start, 2)
        if resp.status_code == 200:
            result = resp.json()["choices"][0]["message"]["content"].strip()
            return {"provider": f"OpenAI ({model})", "latency": elapsed, "translation": result}
        return {"provider": f"OpenAI ({model})", "error": f"HTTP {resp.status_code}: {resp.text[:80]}"}
    except Exception as e:
        return {"provider": f"OpenAI ({model})", "error": str(e)}


def translate_with_gemini(text: str, model: str = "gemini-1.5-flash") -> Dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {"provider": f"Google ({model})", "error": "GEMINI_API_KEY missing"}

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    headers = {"Content-Type": "application/json"}
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {"temperature": 0.2},
    }

    start = time.time()
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=30)
        elapsed = round(time.time() - start, 2)
        if resp.status_code == 200:
            result = (
                resp.json()
                .get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
                .strip()
            )
            return {"provider": f"Google ({model})", "latency": elapsed, "translation": result}
        return {"provider": f"Google ({model})", "error": f"HTTP {resp.status_code}: {resp.text[:80]}"}
    except Exception as e:
        return {"provider": f"Google ({model})", "error": str(e)}


def run_translation_benchmark(
    custom_snippets: List[str] = None,
    course_name: str = "University lecture",
    glossary: str = "none yet",
):
    snippets = custom_snippets or DEFAULT_TEST_SNIPPETS
    print(f"\n==================================================")
    print(f"Evaluating Candidate Translation Models on {len(snippets)} Mixed Sentences")
    print(f"==================================================\n")

    results_by_snippet = []
    processed_context: List[Dict[str, Any]] = []

    for i, original in enumerate(snippets, start=1):
        print(f"\n--- Snippet {i} ---")
        print(f"Original: {original}")

        models = [
            (
                "Groq Qwen3.8-27B correction+translation",
                lambda s=original, i=i: correct_and_translate_with_groq(
                    [{"id": i, "ts": "", "text": s}],
                    course_name=course_name,
                    glossary=glossary,
                    context=processed_context,
                ),
            ),
            ("Groq GPT-OSS-120B", lambda s=original: translate_with_groq(s, "openai/gpt-oss-120b")),
            ("Groq GPT-OSS-20B", lambda s=original: translate_with_groq(s, "openai/gpt-oss-20b")),
            ("Groq Allam-2-7B", lambda s=original: translate_with_groq(s, "allam-2-7b")),
        ]

        snippet_results = {"index": i, "original": original, "translations": []}

        for name, fn in models:
            res = fn()
            if "translation" in res:
                print(f"[{res['provider']}] ({res['latency']}s): {res['translation']}")
                snippet_results["translations"].append(res)
            elif "segments" in res:
                print(f"[{res['provider']}] ({res['latency']}s): {json.dumps(res['segments'], ensure_ascii=False)}")
                snippet_results["translations"].append(res)
                processed_context.extend(
                    {
                        "id": segment["id"],
                        "text": original,
                        "corrected": segment["corrected"],
                    }
                    for segment in res["segments"]
                )
            elif "error" in res and "missing" not in res["error"]:
                print(f"[{name}] ERROR: {res['error']}")
                snippet_results["translations"].append(res)

        results_by_snippet.append(snippet_results)

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    out_file = RESULTS_DIR / f"translation_benchmark_{timestamp}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results_by_snippet, f, ensure_ascii=False, indent=2)

    print(f"\n[Saved] Translation benchmark results: {out_file}")


def main():
    parser = argparse.ArgumentParser(description="Stage 0 Translation Benchmark")
    parser.add_argument("--text", type=str, help="Specific text snippet to test")
    parser.add_argument("--course", default="University lecture", help="Course name supplied to Qwen")
    parser.add_argument("--glossary", default="none yet", help="Course vocabulary/term hints supplied to Qwen")
    args = parser.parse_args()

    if args.text:
        run_translation_benchmark([args.text], args.course, args.glossary)
    else:
        run_translation_benchmark(course_name=args.course, glossary=args.glossary)


if __name__ == "__main__":
    main()
