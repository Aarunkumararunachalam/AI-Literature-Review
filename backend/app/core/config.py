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
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    # Active fallback list contains only verified candidates (gemini-3.7-flash removed;
    # gemini-helium and gemini-3.1-flash-lite exist in models.list() but remain excluded
    # pending a successful generation probe).
    GEMINI_FALLBACK_MODELS: str = "gemini-3.8-flash,gemini-4-hydrogen"
    GEMINI_MAX_MODEL_ATTEMPTS: int = 4
    GEMINI_MAX_CONCURRENCY_PER_MODEL: int = 2
    GEMINI_MAX_OUTPUT_TOKENS: int = 6144
    GEMINI_THINKING_LEVEL: str = "low"
    GEMINI_TIMEOUT_SECONDS: int = 35
    GEMINI_USE_INTERACTIONS: bool = True
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    GEMINI_EMBEDDING_DIMENSIONS: int = 768
    GEMINI_EMBEDDING_BATCH_SIZE: int = 32
    GEMINI_EMBEDDING_MAX_CHARS_PER_BATCH: int = 24000
    GEMINI_EMBEDDING_BATCH_PACING_SECONDS: float = 0.25
    GEMINI_EMBEDDING_MAX_CONCURRENCY: int = 1
    GEMINI_EMBEDDING_CACHE_MAX: int = 512
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    # CORS
    FRONTEND_URL: str = "http://localhost:5173"
    CORS_ALLOWED_ORIGINS: str = ""

    # Storage & Vector DB
    CHROMA_PERSIST_DIRECTORY: str = str(ROOT_DIR / "data" / "chroma_db")
    UPLOAD_DIRECTORY: str = str(ROOT_DIR / "data" / "uploads")
    EXTRACTED_TEXT_DIRECTORY: str = str(ROOT_DIR / "data" / "extracted_text")
    REPORTS_DIRECTORY: str = str(ROOT_DIR / "data" / "reports")
    STORAGE_BACKEND: str = "local"  # local | supabase | s3
    RAG_VECTOR_BACKEND: str = "chroma"  # chroma | pgvector

    # Supabase Free (Cloud Storage + PostgreSQL pgvector)
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_DB_URL: str = ""
    SUPABASE_STORAGE_BUCKET: str = "scholarforge-files"
    SUPABASE_STORAGE_QUOTA_MB: int = 950  # Safety buffer under 1 GB Free quota
    SUPABASE_SIGNED_URL_EXPIRE_SECONDS: int = 300
    SUPABASE_TIMEOUT_SECONDS: int = 30

    # Optional S3 / Cloud Object Storage (legacy local/custom option)
    S3_BUCKET_NAME: str = ""
    S3_ENDPOINT_URL: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_REGION: str = "auto"

    # Limits & RAG
    MAX_UPLOAD_SIZE_MB: int = 20
    MAX_UPLOAD_FILES_PER_REQUEST: int = 5
    MAX_PDF_PAGES: int = 80
    MAX_PAPERS_PER_PROJECT: int = 10
    MAX_CONCURRENT_DOCUMENT_OPS: int = 1
    AI_RATE_LIMIT_PER_MINUTE: int = 15
    AI_RATE_LIMIT_PER_DAY: int = 120
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    RAG_CHUNK_SIZE: int = 1000
    RAG_CHUNK_OVERLAP: int = 150
    RAG_TOP_K: int = 6

    # Academic APIs
    SEMANTIC_SCHOLAR_API_KEY: str = ""
    CROSSREF_MAILTO: str = ""
    ENABLE_OCR_FALLBACK: bool = False

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() == "production"

    @property
    def effective_embedding_model(self) -> str:
        if self.RAG_VECTOR_BACKEND.strip().lower() == "pgvector":
            return self.GEMINI_EMBEDDING_MODEL.strip() or "gemini-embedding-001"
        return self.EMBEDDING_MODEL.strip() or "sentence-transformers/all-MiniLM-L6-v2"

    @property
    def effective_embedding_dimensions(self) -> int:
        if self.RAG_VECTOR_BACKEND.strip().lower() == "pgvector":
            return max(128, int(self.GEMINI_EMBEDDING_DIMENSIONS or 768))
        return 384

    @property
    def cors_origins(self) -> List[str]:
        raw = self.CORS_ALLOWED_ORIGINS.strip() or self.FRONTEND_URL.strip()
        origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip() and o.strip() != "*"]
        if not self.is_production:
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
        return (candidates or ["gemini-3.5-flash-lite"])[:max_attempts]

    @property
    def effective_max_upload_mb(self) -> int:
        configured = max(1, int(self.MAX_UPLOAD_SIZE_MB or 20))
        if self.STORAGE_BACKEND.strip().lower() == "supabase":
            # Respect Supabase Free plan's 50 MB per-file hard ceiling
            return min(configured, 50)
        return configured

    @property
    def max_upload_bytes(self) -> int:
        return self.effective_max_upload_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        dirs: List[str] = []
        if self.RAG_VECTOR_BACKEND.strip().lower() == "chroma":
            dirs.append(self.CHROMA_PERSIST_DIRECTORY)
        if self.STORAGE_BACKEND.strip().lower() == "local":
            dirs.extend([self.UPLOAD_DIRECTORY, self.EXTRACTED_TEXT_DIRECTORY, self.REPORTS_DIRECTORY])
        for directory in dirs:
            Path(directory).mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_directories()
