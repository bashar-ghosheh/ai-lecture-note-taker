import asyncio
import difflib
import json
import logging
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

import httpx
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models import Lecture, LectureExtraction, Segment, StudyPack

logger = logging.getLogger(__name__)
GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

EXTRACTOR_PROMPT = r'''You are an information extractor for university lecture transcripts.

You receive ONE CHUNK (about 10-15 minutes) of a corrected, bilingual lecture transcript. A previous stage already fixed transcription errors and translated Arabic to English. Your job is purely to FIND and LABEL information. Do not interpret, judge importance beyond the scale below, or explain at length.

Extract these five categories from the chunk (empty arrays if absent):

1. concepts — technical concepts or ideas the professor explains.
   - importance: 1-5 (5 = main topic of this chunk, 1 = passing mention).
   - explanation: ONE sentence in your own words of what was said about it.
   - quote: a short VERBATIM quote from the segment proving it was discussed.
   - ts: the exact timestamp string of that quote.
2. difficult_topics — moments where the material was confusing, rushed, unclear, or where the professor acknowledged difficulty.
3. tasks — anything assigned or announced: homework, assignments, problem sets, readings, quizzes, exams, projects, deadlines.
   - due_phrase: the date AS SPOKEN, verbatim. Do not resolve it.
   - type: homework | assignment | reading | quiz | exam | project | deadline | announcement.
4. exam_hints — statements where the professor EXPLICITLY flags exam relevance. Never infer importance.
5. terms — technical terms used in this chunk, with Arabic and English forms and a one-line definition.

STRICT RULES:
• Extract only. Never add knowledge from outside the transcript.
• Every item in concepts, difficult_topics, tasks, and exam_hints MUST have a ts appearing in the provided segments and a quote copied VERBATIM from that segment.
• Terms MUST have a ts appearing in the provided segments.
• Never translate or rename quotes. Arabic quotes stay Arabic.
• Same concept appearing in two chunks is allowed.
• Output JSON only, in this exact shape:
{"concepts":[{"name":"","importance":1,"explanation":"","quote":"","ts":""}],"difficult_topics":[{"topic":"","why":"","quote":"","ts":""}],"tasks":[{"type":"","description":"","due_phrase":"","quote":"","ts":""}],"exam_hints":[{"hint":"","quote":"","ts":""}],"terms":[{"ar":"","en":"","definition":"","ts":""}]}'''

SYNTHESIZER_PROMPT = r'''You are the final stage of a lecture note-taking pipeline: a university study assistant.

You receive structured extractions from an ENTIRE lecture — concepts, difficult topics, tasks, exam hints, and terms, each with verbatim quotes and timestamps. Turn this raw material into ONE study pack.

Produce ALL of the following:
1. lecture_notes — clean markdown notes grouped by TOPIC, not by time. Include key formulas and terms with Arabic and English names. Anchor claims to timestamps inline, like [01:12:30], where useful.
2. key_concepts — the 5-12 most important concepts of THIS lecture, ranked most important first, each with a 1-2 sentence explanation and its ts.
3. study_priorities — a short ordered list: what to review first and why, combining importance, difficulty, and exam hints.
4. tasks — the consolidated task list. Resolve each due_phrase against the LECTURE DATE into due_date (ISO format) where possible; set uncertain true when it cannot be resolved. Keep the verbatim quote and ts.
5. exam_hints — every explicit exam emphasis, each with quote and ts.
6. flashcards — 10-20 cards covering this lecture's concepts. Prefer Arabic front and English back when a term exists in both languages. Every card must be grounded in the extractions.
7. quiz — 5-10 questions testing this lecture, with answers and formats definition, mcq, or problem.

RULES:
• Use ONLY the provided extractions. No outside knowledge, invented facts, examples, or numbers.
• Every task, exam hint, and key concept keeps its original ts and quote. Never invent a timestamp.
• Study materials are in English; keep Arabic terms where they are the professor's terminology.
• Output JSON only, in this exact shape:
{"lecture_notes":"markdown","key_concepts":[{"name":"","explanation":"","ts":""}],"study_priorities":[{"what":"","why":""}],"tasks":[{"type":"","description":"","due_date":null,"uncertain":false,"quote":"","ts":""}],"exam_hints":[{"hint":"","quote":"","ts":""}],"flashcards":[{"front":"","back":""}],"quiz":[{"question":"","answer":"","format":"definition"}]}'''


def _normalize(value: str) -> str:
    value = re.sub(r"[\u064B-\u065F\u0670]", "", value or "")
    return " ".join(value.split()).strip().casefold()


def _format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def _quote_matches(quote: str, source: str) -> bool:
    quote_norm = _normalize(quote)
    source_norm = _normalize(source)
    if not quote_norm or quote_norm in source_norm:
        return bool(quote_norm)
    quote_words = quote_norm.split()
    source_words = source_norm.split()
    if len(quote_words) > len(source_words):
        return False
    width = len(quote_words)
    return any(
        difflib.SequenceMatcher(None, quote_norm, " ".join(source_words[i:i + width])).ratio() >= 0.9
        for i in range(len(source_words) - width + 1)
    )


class StudyService:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.groq_api_key

    async def _chat(self, model: str, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY is not configured.")
        payload = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = None
            for attempt in range(3):
                response = await client.post(GROQ_CHAT_URL, headers=headers, json=payload)
                if response.status_code != 429 or attempt == 2:
                    break
                # Groq includes a short retry window in the rate-limit error;
                # wait briefly rather than failing the entire study pack.
                await asyncio.sleep(3 * (attempt + 1))
        if response is None or response.status_code != 200:
            code = response.status_code if response is not None else "unknown"
            body = response.text[:300] if response is not None else "no response"
            raise RuntimeError(f"Groq {model} error {code}: {body}")
        try:
            raw = response.json()["choices"][0]["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            return json.loads(raw)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Groq {model} returned invalid JSON.") from exc

    @staticmethod
    def _validate_extraction(payload: Dict[str, Any], segments: List[Dict[str, str]]) -> Dict[str, Any]:
        categories = ("concepts", "difficult_topics", "tasks", "exam_hints", "terms")
        if any(not isinstance(payload.get(category), list) for category in categories):
            raise ValueError("Extractor response is missing one or more required arrays.")
        by_ts = {segment["ts"]: segment for segment in segments}
        quote_categories = {
            "concepts": ("quote", "ts"),
            "difficult_topics": ("quote", "ts"),
            "tasks": ("quote", "ts"),
            "exam_hints": ("quote", "ts"),
            "terms": ("ts",),
        }
        for category, fields in quote_categories.items():
            for item in payload[category]:
                if not all(field in item for field in fields) or item.get("ts") not in by_ts:
                    raise ValueError(f"Invalid {category} evidence.")
                if "quote" in fields and not any(
                    _quote_matches(item["quote"], candidate)
                    for candidate in (
                        by_ts[item["ts"]].get("text", ""),
                        by_ts[item["ts"]].get("corrected", ""),
                        by_ts[item["ts"]].get("english", ""),
                    )
                ):
                    raise ValueError(f"Quote not found for {category} at {item['ts']}.")
        for item in payload["concepts"]:
            if not isinstance(item.get("importance"), int) or not 1 <= item["importance"] <= 5:
                raise ValueError("Concept importance must be an integer from 1 to 5.")
        valid_task_types = {"homework", "assignment", "reading", "quiz", "exam", "project", "deadline", "announcement"}
        for item in payload["tasks"]:
            if item.get("type") not in valid_task_types:
                raise ValueError("Invalid task type.")
        return payload

    async def extract_window(
        self,
        segments: List[Dict[str, str]],
        course_name: str,
        glossary: str,
    ) -> Dict[str, Any]:
        user_prompt = (
            f"COURSE: {course_name}\n\n"
            f"COURSE VOCABULARY:\n{glossary or 'none yet'}\n\n"
            "SEGMENTS:\n"
            f"{json.dumps(segments, ensure_ascii=False, indent=2)}\n\n"
            "Return the JSON extraction now."
        )
        payload = await self._chat(settings.extraction_model, EXTRACTOR_PROMPT, user_prompt)
        return self._validate_extraction(payload, segments)

    async def synthesize(
        self,
        extractions: List[Dict[str, Any]],
        course_name: str,
        lecture_date: datetime,
    ) -> Dict[str, Any]:
        user_prompt = (
            f"COURSE: {course_name}\n"
            f"LECTURE DATE: {lecture_date.date().isoformat()}\n\n"
            "EXTRACTIONS FROM THE ENTIRE LECTURE:\n"
            f"{json.dumps(extractions, ensure_ascii=False, indent=2)}\n\n"
            "Return the JSON study pack now."
        )
        payload = await self._chat(settings.synthesis_model, SYNTHESIZER_PROMPT, user_prompt)
        required = ("lecture_notes", "key_concepts", "study_priorities", "tasks", "exam_hints", "flashcards", "quiz")
        if any(field not in payload for field in required):
            raise ValueError("Synthesizer response is missing one or more required fields.")
        return payload

    async def build_study_pack(self, db: Session, lecture: Lecture) -> StudyPack:
        existing = db.query(StudyPack).filter(StudyPack.lecture_id == lecture.id).first()
        if existing and existing.status == "completed":
            return existing
        if not existing:
            existing = StudyPack(lecture_id=lecture.id, status="processing")
            db.add(existing)
            db.commit()
            db.refresh(existing)
        else:
            existing.status = "processing"
            existing.error_message = None
            db.commit()

        try:
            segments = db.query(Segment).filter(Segment.lecture_id == lecture.id).order_by(Segment.start_time, Segment.id).all()
            windows: Dict[int, List[Segment]] = {}
            for segment in segments:
                windows.setdefault(int(segment.start_time // 600), []).append(segment)

            extraction_payloads: List[Dict[str, Any]] = []
            for window_index, window_segments in sorted(windows.items()):
                prepared = [
                    {
                        "id": segment.id,
                        "ts": _format_timestamp(segment.start_time),
                        "text": segment.original_text,
                        "corrected": segment.corrected_text or segment.original_text,
                        "english": segment.english_text or "",
                    }
                    for segment in window_segments
                ]
                extraction = db.query(LectureExtraction).filter(
                    LectureExtraction.lecture_id == lecture.id,
                    LectureExtraction.window_index == window_index,
                ).first()
                if extraction and extraction.status == "completed" and extraction.payload_json:
                    payload = json.loads(extraction.payload_json)
                else:
                    payload = await self.extract_window(
                        prepared,
                        lecture.course.name if lecture.course else "University lecture",
                        lecture.course.vocab_prompt if lecture.course else "none yet",
                    )
                    if not extraction:
                        extraction = LectureExtraction(
                            lecture_id=lecture.id,
                            window_index=window_index,
                            start_time=window_segments[0].start_time,
                            end_time=window_segments[-1].end_time,
                        )
                        db.add(extraction)
                    extraction.payload_json = json.dumps(payload, ensure_ascii=False)
                    extraction.status = "completed"
                    extraction.error_message = None
                    db.commit()
                extraction_payloads.append({"window_index": window_index, "segments": prepared, "extraction": payload})

            payload = await self.synthesize(
                extraction_payloads,
                lecture.course.name if lecture.course else "University lecture",
                lecture.started_at,
            )
            existing.payload_json = json.dumps(payload, ensure_ascii=False)
            existing.status = "completed"
            existing.error_message = None
        except Exception as exc:
            logger.exception("Study pack generation failed for lecture %s", lecture.id)
            existing.status = "failed"
            existing.error_message = str(exc)[:1000]
        db.commit()
        db.refresh(existing)
        return existing


study_service = StudyService()
