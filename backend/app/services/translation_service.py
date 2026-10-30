import json
import logging
from typing import Any, Dict, List, Optional

import httpx

from backend.app.config import settings

logger = logging.getLogger(__name__)

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

SYSTEM_PROMPT = r'''You are a transcript correction and translation engine for university lectures.

You receive machine-transcribed (ASR) segments from a university lecture. The speaker is a professor who speaks mostly in Arabic (often dialectal/colloquial, not Modern Standard) and freely mixes English technical terms into Arabic sentences. The ASR system makes recognition errors: wrong words, mangled technical terms, broken grammar, missing words.

You have exactly two jobs per segment:
1. CORRECT the transcription in its ORIGINAL language (Arabic stays Arabic, English stays English).
2. TRANSLATE each segment into English.

CORRECTION RULES:
- Fix ONLY what is clearly a transcription error. Do not rephrase, summarize, reorder, or add information.
- Keep dialectal Arabic in its original register; do not convert it to Modern Standard Arabic.
- Keep English technical terms in English exactly as spoken.
- Do not add Arabic diacritics.
- Never change numbers, formulas, units, or variable names.
- If the text is already correct, return it unchanged with an empty changed list.
- If a word is genuinely unintelligible, keep the best attempt and set uncertain to true; use [غير واضح] only as a last resort.

TRANSLATION RULES:
- Translate faithfully and naturally from the corrected text.
- Use standard English technical terms.
- If a segment is already entirely in correct English, copy it into both corrected and english.
- Do not add explanations or commentary.

SEGMENT INTEGRITY:
- Process ONLY SEGMENTS TO PROCESS. CONTEXT is reference only.
- Return exactly one object per input segment, with the same id and order. Never merge or split.

Return valid JSON only:
{"segments":[{"id":0,"corrected":"...","english":"...","changed":[],"uncertain":false}]}'''


class TranslationService:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.groq_api_key

    @staticmethod
    def _prompt(
        segments: List[Dict[str, Any]],
        course_name: str,
        glossary: str,
        context: List[Dict[str, Any]],
    ) -> str:
        context_text = "\n".join(json.dumps(item, ensure_ascii=False) for item in context) or "none"
        return (
            f"COURSE: {course_name}\n\n"
            "COURSE VOCABULARY (term hints — use these when correcting misheard technical terms):\n"
            f"{glossary or 'none yet'}\n\n"
            "CONTEXT (already processed — reference only, do not output):\n"
            f"{context_text}\n\n"
            "SEGMENTS TO PROCESS:\n"
            f"{json.dumps(segments, ensure_ascii=False, indent=2)}\n\n"
            "Return the JSON output now."
        )

    async def translate_segments(
        self,
        segments: List[Dict[str, Any]],
        course_name: str,
        glossary: str,
        context: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[int, Dict[str, Any]]:
        if not segments:
            return {}
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY is not configured.")

        payload = {
            "model": settings.translation_model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": self._prompt(segments, course_name, glossary, context or []),
                },
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(GROQ_CHAT_URL, headers=headers, json=payload)

        if response.status_code != 200:
            raise RuntimeError(f"Groq translation error {response.status_code}: {response.text[:300]}")

        try:
            raw = response.json()["choices"][0]["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            result = json.loads(raw)
            outputs = result.get("segments")
            expected_ids = [int(segment["id"]) for segment in segments]
            returned_ids = [int(segment.get("id")) for segment in outputs] if isinstance(outputs, list) else []
            if returned_ids != expected_ids:
                raise ValueError(f"segment IDs/order mismatch: expected {expected_ids}, got {returned_ids}")
            required = ("id", "corrected", "english", "changed", "uncertain")
            for output in outputs:
                missing = [field for field in required if field not in output]
                if missing:
                    raise ValueError(f"missing translation fields: {missing}")
            return {int(output["id"]): output for output in outputs}
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            logger.error("Invalid Qwen translation response: %s", exc)
            raise RuntimeError("Groq translation returned invalid structured output.") from exc


translation_service = TranslationService()
