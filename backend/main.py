from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from fastapi.staticfiles import StaticFiles

from backend.app.config import BASE_DIR, settings
from backend.app.database import Base, SessionLocal, engine, ensure_schema
from backend.app.models import Course
from backend.app.routers import courses, lectures


def seed_default_courses():
    db = SessionLocal()
    try:
        # Check if Computer Architecture course exists
        existing = db.query(Course).filter(Course.id == "arch-301").first()
        if not existing:
            default_course = Course(
                id="arch-301",
                name="Computer Architecture",
                code="ENCS3330",
                vocab_prompt=(
                    "MIPS, Instruction Set Architecture, ISA, Registers, R32, "
                    "Instruction Formats, Addressing Modes, Assembly Language, "
                    "ARM Programming, Organization, ALU, Datapath, Pipeline, Hazard, Cache"
                ),
            )
            db.add(default_course)
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: create tables and seed defaults
    Base.metadata.create_all(bind=engine)
    ensure_schema()
    seed_default_courses()
    yield


app = FastAPI(
    title="AI Lecture Note-Taker API",
    description="Backend service for real-time bilingual lecture transcription and synthesis",
    version="1.0.0",
    lifespan=lifespan,
)

# Enable CORS for Phone PWA access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API Routers
app.include_router(courses.router)
app.include_router(lectures.router)

@app.get("/api/health", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "app": settings.app_name,
        "database": "connected",
        "stt_model": settings.default_stt_model,
        "groq_configured": bool(settings.groq_api_key),
    }


# Keep this catch-all mount after every API route so it cannot swallow
# /api/health or the router endpoints.
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


# Mount Frontend PWA at root
FRONTEND_DIR = BASE_DIR / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
