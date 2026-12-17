from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AI-Powered Literature Review Tool"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"

    # Database
    MONGODB_URI: str = ""
    DATABASE_NAME: str = "ai_literature_review"
    ALLOW_LOCAL_DB_FALLBACK: bool = True

    # Auth & Security
    JWT_SECRET: str = "dev-only-insecure-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    # AI Providers
    AI_PROVIDER: str = "gemini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"
    GEMINI_FALLBACK_MODELS: str = "gemini-3.5-flash-lite,gemini-3.7-flash,gemini-4-hydrogen"
    GEMINI_MAX_MODEL_ATTEMPTS: int = 4
    GEMINI_THINKING_LEVEL: str = "low"
    GEMINI_TIMEOUT_SECONDS: int = 35
    GEMINI_USE_INTERACTIONS: bool = True
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    # CORS
    FRONTEND_URL: str = "http://localhost:5173"

    # Storage & Vector DB
    CHROMA_PERSIST_DIRECTORY: str = str(ROOT_DIR / "data" / "chroma_db")
    UPLOAD_DIRECTORY: str = str(ROOT_DIR / "data" / "uploads")
    EXTRACTED_TEXT_DIRECTORY: str = str(ROOT_DIR / "data" / "extracted_text")
    REPORTS_DIRECTORY: str = str(ROOT_DIR / "data" / "reports")
    STORAGE_BACKEND: str = "local"

    # Optional S3 / Cloud Object Storage
    S3_BUCKET_NAME: str = ""
    S3_ENDPOINT_URL: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_REGION: str = "auto"

    # Limits & RAG
    MAX_UPLOAD_SIZE_MB: int = 20
    MAX_PAPERS_PER_PROJECT: int = 10
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    RAG_CHUNK_SIZE: int = 1000
    RAG_CHUNK_OVERLAP: int = 150
    RAG_TOP_K: int = 6

    # Academic APIs
    SEMANTIC_SCHOLAR_API_KEY: str = ""
    CROSSREF_MAILTO: str = ""
    ENABLE_OCR_FALLBACK: bool = False

    @property
    def cors_origins(self) -> List[str]:
        origins = [o.strip() for o in self.FRONTEND_URL.split(",") if o.strip()]
        for local_origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            if local_origin not in origins:
                origins.append(local_origin)
        return origins

    @property
    def gemini_model_candidates(self) -> List[str]:
        raw = [self.GEMINI_MODEL] + [m.strip() for m in self.GEMINI_FALLBACK_MODELS.split(",") if m.strip()]
        candidates: List[str] = []
        for item in raw:
            clean = item.strip()
            if clean.startswith("models/"):
                clean = clean[len("models/") :]
            if clean and clean not in candidates:
                candidates.append(clean)
        max_attempts = max(1, int(self.GEMINI_MAX_MODEL_ATTEMPTS or 4))
        return (candidates or ["gemini-3.8-flash"])[:max_attempts]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    def ensure_directories(self) -> None:
        for directory in (
            self.CHROMA_PERSIST_DIRECTORY,
            self.UPLOAD_DIRECTORY,
            self.EXTRACTED_TEXT_DIRECTORY,
            self.REPORTS_DIRECTORY,
        ):
            Path(directory).mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_directories()
