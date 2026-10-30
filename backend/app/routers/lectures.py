import asyncio
import datetime
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import Course, Lecture
from backend.app.schemas import (
    ChunkUploadResponse,
    LectureCreate,
    LectureDetailResponse,
    LectureResponse,
    SegmentResponse,
    StudyPackResponse,
)
from backend.app.services.pipeline import process_audio_chunk
from backend.app.services.sse_broadcaster import broadcaster
from backend.app.services.study_service import study_service

router = APIRouter(prefix="/api/lectures", tags=["Lectures"])


@router.post("", response_model=LectureResponse, status_code=status.HTTP_201_CREATED)
def start_lecture(lecture_in: LectureCreate, db: Session = Depends(get_db)):
    """Start a new lecture recording session for a course."""
    course = db.query(Course).filter(Course.id == lecture_in.course_id).first()
    if not course:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Course '{lecture_in.course_id}' not found. Please create the course first.",
        )

    lecture = Lecture(
        course_id=lecture_in.course_id,
        title=lecture_in.title,
        status="recording",
        started_at=datetime.datetime.utcnow(),
    )
    db.add(lecture)
    db.commit()
    db.refresh(lecture)
    return lecture


@router.get("", response_model=List[LectureResponse])
def list_lectures(course_id: Optional[str] = None, db: Session = Depends(get_db)):
    """List lectures, optionally filtered by course_id."""
    query = db.query(Lecture)
    if course_id:
        query = query.filter(Lecture.course_id == course_id)
    return query.order_by(Lecture.started_at.desc()).all()


@router.get("/{lecture_id}", response_model=LectureDetailResponse)
def get_lecture_details(lecture_id: str, db: Session = Depends(get_db)):
    """Retrieve full lecture transcript and metadata."""
    lecture = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    return lecture


@router.get("/{lecture_id}/study-pack", response_model=StudyPackResponse)
def get_study_pack(lecture_id: str, db: Session = Depends(get_db)):
    lecture = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    pack = lecture.study_pack
    if not pack:
        return StudyPackResponse(lecture_id=lecture_id, status="not_started")
    payload = json.loads(pack.payload_json) if pack.payload_json else None
    return StudyPackResponse(
        lecture_id=lecture_id,
        status=pack.status,
        payload=payload,
        error=pack.error_message,
    )


@router.post("/{lecture_id}/chunks", response_model=ChunkUploadResponse)
async def upload_audio_chunk(
    lecture_id: str,
    chunk_index: int = Form(...),
    audio: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Ingest a 10-15s audio chunk from the recording client:
    - Transcribes with Groq Whisper Turbo using course vocabulary.
    - Saves timestamped segments to SQLite.
    - Broadcasts new segments over SSE.
    """
    lecture = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found.")
    if lecture.status != "recording":
        raise HTTPException(status_code=409, detail="Lecture is already completed.")
    if chunk_index < 0:
        raise HTTPException(status_code=400, detail="chunk_index must be zero or greater.")

    # Groq's audio endpoint has a 25 MB request limit. Read one extra byte so
    # oversized uploads can be rejected without forwarding them upstream.
    max_audio_bytes = 25 * 1024 * 1024
    audio_bytes = await audio.read(max_audio_bytes + 1)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Uploaded audio chunk was empty.")
    if len(audio_bytes) > max_audio_bytes:
        raise HTTPException(status_code=413, detail="Audio chunk exceeds the 25 MB limit.")

    filename = audio.filename or f"chunk_{chunk_index}.webm"
    content_type = audio.content_type or "audio/webm"

    try:
        segments = await process_audio_chunk(
            db=db,
            lecture_id=lecture_id,
            chunk_index=chunk_index,
            audio_bytes=audio_bytes,
            filename=filename,
            mime_type=content_type,
        )
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except Exception as e:
        # Keep provider internals and configuration details out of the client
        # response; they are logged server-side for diagnosis.
        import logging
        logging.getLogger(__name__).exception("Transcription pipeline failed")
        raise HTTPException(
            status_code=502,
            detail="Transcription provider failed while processing the audio chunk.",
        ) from e

    segment_responses = [SegmentResponse.model_validate(s, from_attributes=True) for s in segments]
    return ChunkUploadResponse(
        status="success",
        chunk_index=chunk_index,
        segments_created=len(segments),
        new_segments=segment_responses,
    )


@router.post("/{lecture_id}/finish", response_model=LectureResponse)
async def finish_lecture(lecture_id: str, db: Session = Depends(get_db)):
    """Mark a lecture as completed."""
    lecture = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found.")

    lecture.status = "completed"
    lecture.ended_at = datetime.datetime.utcnow()
    db.commit()
    await study_service.build_study_pack(db, lecture)
    db.refresh(lecture)
    return lecture


@router.get("/{lecture_id}/events")
async def stream_lecture_events(lecture_id: str, request: Request, db: Session = Depends(get_db)):
    """
    Server-Sent Events (SSE) stream for real-time live transcript updates.
    Yields 'new_segment' events whenever a chunk is transcribed.
    """
    lecture = db.query(Lecture).filter(Lecture.id == lecture_id).first()
    if not lecture:
        raise HTTPException(status_code=404, detail="Lecture not found.")

    queue = await broadcaster.subscribe(lecture_id)

    async def event_generator():
        try:
            # Send initial keepalive
            yield f": connected to lecture {lecture_id}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    # Wait for next event with a periodic heartbeat
                    message = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield message
                except asyncio.TimeoutError:
                    # Send comment heartbeat to prevent proxy timeout
                    yield ": ping\n\n"
        finally:
            await broadcaster.unsubscribe(lecture_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
