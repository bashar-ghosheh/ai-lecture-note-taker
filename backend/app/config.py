import os
from pathlib import Path
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    app_name: str = "AI Lecture Note-Taker"
    debug: bool = False
    database_url: str = f"sqlite:///{DATA_DIR / 'lectures.db'}"
    groq_api_key: str = ""
    default_stt_model: str = "whisper-large-v3-turbo"
    default_language: str = "ar"
    translation_model: str = "qwen/qwen3.8-27b"
    extraction_model: str = "qwen/qwen3.8-27b"
    synthesis_model: str = "openai/gpt-oss-120b"
    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    @property
    def allowed_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    class Config:
        env_file = str(BASE_DIR / ".env")
        env_file_encoding = "utf-8"
        extra = "ignore"


settings = Settings()
