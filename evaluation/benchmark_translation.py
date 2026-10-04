import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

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


def run_translation_benchmark(custom_snippets: List[str] = None):
    snippets = custom_snippets or DEFAULT_TEST_SNIPPETS
    print(f"\n==================================================")
    print(f"Evaluating Candidate Translation Models on {len(snippets)} Mixed Sentences")
    print(f"==================================================\n")

    results_by_snippet = []

    for i, original in enumerate(snippets, start=1):
        print(f"\n--- Snippet {i} ---")
        print(f"Original: {original}")

        models = [
            ("Groq Llama-3.3-70b", lambda s=original: translate_with_groq(s, "llama-3.3-70b-versatile")),
            ("Groq Llama-3.1-8b", lambda s=original: translate_with_groq(s, "llama-3.1-8b-instant")),
            ("OpenAI GPT-4o-mini", lambda s=original: translate_with_openai(s, "gpt-4o-mini")),
            ("Gemini 1.5 Flash", lambda s=original: translate_with_gemini(s, "gemini-1.5-flash")),
        ]

        snippet_results = {"index": i, "original": original, "translations": []}

        for name, fn in models:
            res = fn()
            if "translation" in res:
                print(f"[{res['provider']}] ({res['latency']}s): {res['translation']}")
                snippet_results["translations"].append(res)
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
    args = parser.parse_args()

    if args.text:
        run_translation_benchmark([args.text])
    else:
        run_translation_benchmark()


if __name__ == "__main__":
    main()
