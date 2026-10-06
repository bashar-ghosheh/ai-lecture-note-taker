import logging
from typing import Any, Dict, List, Optional
import httpx
from backend.app.config import settings

logger = logging.getLogger(__name__)

GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


class STTService:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or settings.groq_api_key

    async def transcribe_chunk(
        self,
        audio_bytes: bytes,
        filename: str = "chunk.webm",
        mime_type: str = "audio/webm",
        prompt: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Transcribe an audio chunk using Groq Whisper Large v3 Turbo.
        Returns a list of segment dicts with keys: start, end, text.
        """
        if not self.api_key:
            raise ValueError("GROQ_API_KEY is not configured in settings or environment.")

        headers = {
            "Authorization": f"Bearer {self.api_key}",
        }

        data = {
            "model": settings.default_stt_model,
            "response_format": "verbose_json",
            "language": settings.default_language,
            "temperature": "0",
        }
        if prompt:
            data["prompt"] = prompt

        files = {
            "file": (filename, audio_bytes, mime_type),
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                GROQ_STT_URL,
                headers=headers,
                data=data,
                files=files,
            )

        if resp.status_code != 200:
            logger.error(f"Groq STT failed: HTTP {resp.status_code} - {resp.text}")
            raise RuntimeError(f"Groq STT error {resp.status_code}: {resp.text}")

        result = resp.json()
        raw_segments = result.get("segments", [])

        parsed_segments = []
        if raw_segments:
            for s in raw_segments:
                text = s.get("text", "").strip()
                if text:
                    parsed_segments.append({
                        "start": float(s.get("start", 0.0)),
                        "end": float(s.get("end", 0.0)),
                        "text": text,
                    })
        elif result.get("text", "").strip():
            # Fallback if no fine-grained segments returned
            parsed_segments.append({
                "start": 0.0,
                "end": 0.0,
                "text": result.get("text", "").strip(),
            })

        return parsed_segments


stt_service = STTService()
