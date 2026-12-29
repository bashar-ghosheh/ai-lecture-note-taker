import datetime
import uuid
from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from backend.app.database import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


class Course(Base):
    __tablename__ = "courses"

    id = Column(String(64), primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    code = Column(String(64), nullable=True)
    vocab_prompt = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    lectures = relationship("Lecture", back_populates="course", cascade="all, delete-orphan")


class Lecture(Base):
    __tablename__ = "lectures"

    id = Column(String(36), primary_key=True, default=generate_uuid, index=True)
    course_id = Column(String(64), ForeignKey("courses.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    status = Column(String(32), default="recording", index=True)  # "recording" or "completed"
    started_at = Column(DateTime, default=datetime.datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)

    course = relationship("Course", back_populates="lectures")
    segments = relationship("Segment", back_populates="lecture", cascade="all, delete-orphan", order_by="Segment.start_time")
    extractions = relationship("LectureExtraction", back_populates="lecture", cascade="all, delete-orphan")
    study_pack = relationship("StudyPack", back_populates="lecture", uselist=False, cascade="all, delete-orphan")


class Segment(Base):
    __tablename__ = "segments"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    lecture_id = Column(String(36), ForeignKey("lectures.id"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False, index=True)
    start_time = Column(Float, nullable=False)
    end_time = Column(Float, nullable=False)
    original_text = Column(Text, nullable=False)
    corrected_text = Column(Text, nullable=True)
    english_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    lecture = relationship("Lecture", back_populates="segments")


class LectureExtraction(Base):
    __tablename__ = "lecture_extractions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lecture_id = Column(String(36), ForeignKey("lectures.id"), nullable=False, index=True)
    window_index = Column(Integer, nullable=False)
    start_time = Column(Float, nullable=False)
    end_time = Column(Float, nullable=False)
    payload_json = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="completed")
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    lecture = relationship("Lecture", back_populates="extractions")


class StudyPack(Base):
    __tablename__ = "study_packs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    lecture_id = Column(String(36), ForeignKey("lectures.id"), nullable=False, unique=True, index=True)
    status = Column(String(32), nullable=False, default="pending")
    payload_json = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    lecture = relationship("Lecture", back_populates="study_pack")
