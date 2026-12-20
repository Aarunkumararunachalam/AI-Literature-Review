import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from app.api.routes import analysis, auth, citations, dashboard, papers, projects, rag, reports, search
from app.core.config import settings
from app.core.database import DatabaseUnavailableError, db_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_directories()
    if settings.is_production:
        if (
            not settings.JWT_SECRET
            or settings.JWT_SECRET == "dev-only-insecure-secret-change-in-production"
            or len(settings.JWT_SECRET) < 16
        ):
            raise RuntimeError("Unsafe JWT_SECRET in production environment. Set a strong JWT_SECRET (>=16 chars).")
        if settings.ALLOW_LOCAL_DB_FALLBACK:
            logger.warning("ALLOW_LOCAL_DB_FALLBACK is true in production. Set it to false for cloud deployment.")
        if not settings.cors_origins:
            logger.warning("No CORS_ALLOWED_ORIGINS/FRONTEND_URL configured for production.")
    try:
        db_manager.connect()
    except DatabaseUnavailableError as exc:
        logger.error("Startup database connection warning: %s", exc)
    yield
    db_manager.close()


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AI-Powered Literature Review, Academic Discovery, Multi-Paper Analysis, and RAG Research Assistant",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DatabaseUnavailableError)
async def database_unavailable_handler(_request: Request, exc: DatabaseUnavailableError):
    return JSONResponse(
        status_code=503,
        content={"detail": str(exc)},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled server exception: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal server error occurred."},
    )


@app.get("/api/health", tags=["Health"])
def health_check():
    db_mode = (
        "mongomock_local_fallback"
        if db_manager.is_mock
        else ("mongodb" if db_manager.is_connected else "mongodb_unavailable")
    )
    return {
        "status": "ok" if (db_manager.is_connected or db_manager.is_mock) else "degraded",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
        "database_mode": db_mode,
        "database_connected": db_manager.is_connected,
        "storage_backend": settings.STORAGE_BACKEND,
        "vector_backend": settings.RAG_VECTOR_BACKEND,
        "embedding_model": settings.effective_embedding_model,
        "embedding_dimensions": settings.effective_embedding_dimensions,
        "ai_provider": settings.AI_PROVIDER,
        "gemini_model": settings.GEMINI_MODEL,
        "gemini_fallback_models": settings.GEMINI_FALLBACK_MODELS,
        "gemini_candidates": settings.gemini_model_candidates,
    }


app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(search.router)
app.include_router(papers.router)
app.include_router(analysis.router)
app.include_router(rag.router)
app.include_router(citations.router)
app.include_router(reports.router)
app.include_router(dashboard.router)
