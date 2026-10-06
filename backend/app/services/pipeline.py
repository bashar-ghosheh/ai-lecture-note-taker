import logging
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import func

from backend.app.models import Lecture, Segment
from backend.app.services.stt_service import stt_service
from backend.app.services.sse_broadcaster import broadcaster

logger = logging.getLogger(__name__)


async def process_audio_chunk(
    db: Session,
    lecture_id: str,
    chunk_index: int,
    audio_bytes: bytes,
    filename: str = "chunk.webm",
    mime_type: str = "audio/webm",
) -> List[Segment]:
    """
    Ingests an audio chunk for a lecture:
    1. Looks up lecture & course vocabulary prompt.
    2. Sends chunk to Groq STT (Whisper Large v3 Turbo).
    3. Calculates cumulative global timestamps.
    4. Persists segments to SQLite.
    5. Broadcasts new segments over SSE.
    """
    lecture = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lecture:
        raise ValueError(f"Lecture '{lecture_id}' not found.")
    if lecture.status != "recording":
        raise ValueError(f"Lecture '{lecture_id}' is not recording.")
    if chunk_index < 0:
        raise ValueError("chunk_index must be zero or greater.")

    # A phone may retry an upload after a network timeout. Do not pay Groq
    # twice or create duplicate transcript rows for the same chunk.
    existing_segments = (
        db.query(Segment)
        .filter(
            Segment.lecture_id == lecture_id,
            Segment.chunk_index == chunk_index,
        )
        .order_by(Segment.start_time, Segment.id)
        .all()
    )
    if existing_segments:
        logger.info(
            "Chunk %s for lecture %s already processed; returning existing segments.",
            chunk_index,
            lecture_id,
        )
        return existing_segments

    # Retrieve course vocabulary prompt
    vocab_prompt = lecture.course.vocab_prompt if lecture.course else None

    # Transcribe via Groq
    raw_segments = await stt_service.transcribe_chunk(
        audio_bytes=audio_bytes,
        filename=filename,
        mime_type=mime_type,
        prompt=vocab_prompt,
    )

    if not raw_segments:
        logger.info(f"Chunk {chunk_index} for lecture {lecture_id} produced no text (silence).")
        return []

    # Calculate global timeline base offset from previous segments in database
    latest_end_time = (
        db.query(func.max(Segment.end_time))
        .filter(Segment.lecture_id == lecture_id)
        .scalar()
    )
    base_offset = float(latest_end_time) if latest_end_time is not None else 0.0

    created_segments: List[Segment] = []
    for seg_data in raw_segments:
        global_start = round(base_offset + seg_data["start"], 2)
        global_end = round(base_offset + seg_data["end"], 2)

        segment = Segment(
            lecture_id=lecture_id,
            chunk_index=chunk_index,
            start_time=global_start,
            end_time=global_end,
            original_text=seg_data["text"],
            english_text=None,  # Populated in Stage 3 translation pass
        )
        db.add(segment)
        created_segments.append(segment)

    db.commit()
    for s in created_segments:
        db.refresh(s)

    # Broadcast new segments to any active SSE listeners
    for s in created_segments:
        await broadcaster.broadcast(
            lecture_id=lecture_id,
            event_type="new_segment",
            data={
                "id": s.id,
                "chunk_index": s.chunk_index,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "original_text": s.original_text,
                "english_text": s.english_text,
                "created_at": s.created_at.isoformat(),
            },
        )

    logger.info(
        f"Chunk {chunk_index} processed: {len(created_segments)} segments saved for lecture {lecture_id}."
    )
    return created_segments
