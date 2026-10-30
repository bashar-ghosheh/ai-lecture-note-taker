import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# ================= Course Schemas =================
class CourseBase(BaseModel):
    name: str = Field(..., example="Computer Architecture")
    code: Optional[str] = Field(None, example="ENCS3330")
    vocab_prompt: Optional[str] = Field(
        None,
        example="MIPS, Instruction Formats, Addressing Modes, Registers, R32, Assembly Language, ARM",
    )


class CourseCreate(CourseBase):
    id: str = Field(..., example="arch-301")


class CourseResponse(CourseBase):
    id: str
    created_at: datetime.datetime

    class Config:
        from_attributes = True


# ================= Segment Schemas =================
class SegmentResponse(BaseModel):
    id: int
    chunk_index: int
    start_time: float
    end_time: float
    original_text: str
    corrected_text: Optional[str] = None
    english_text: Optional[str] = None
    created_at: datetime.datetime

    class Config:
        from_attributes = True


# ================= Lecture Schemas =================
class LectureCreate(BaseModel):
    course_id: str = Field(..., example="arch-301")
    title: str = Field(..., example="Lecture 3: MIPS Architecture & Addressing Modes")


class LectureResponse(BaseModel):
    id: str
    course_id: str
    title: str
    status: str
    started_at: datetime.datetime
    ended_at: Optional[datetime.datetime] = None

    class Config:
        from_attributes = True


class LectureDetailResponse(LectureResponse):
    course: Optional[CourseResponse] = None
    segments: List[SegmentResponse] = Field(default_factory=list)


class StudyPackResponse(BaseModel):
    lecture_id: str
    status: str
    payload: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class ChunkUploadResponse(BaseModel):
    status: str
    chunk_index: int
    segments_created: int
    new_segments: List[SegmentResponse]
