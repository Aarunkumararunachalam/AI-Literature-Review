import logging
import re
from typing import Optional

import certifi
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

from app.core.config import settings

logger = logging.getLogger(__name__)


class DatabaseUnavailableError(RuntimeError):
    """Raised when the configured MongoDB database cannot be reached."""


def _sanitize_db_error(msg: str) -> str:
    # Redact any credentials embedded in mongodb URIs
    return re.sub(r"(mongodb(?:\+srv)?://)([^:@/\s]+):([^@/\s]+)@", r"\1<user>:<redacted>@", str(msg))


class DatabaseManager:
    def __init__(self) -> None:
        self._client: Optional[MongoClient] = None
        self._db: Optional[Database] = None
        self._is_mock: bool = False
        self._connection_error: Optional[str] = None

    def connect(self) -> Database:
        if self._db is not None:
            return self._db

        uri = settings.MONGODB_URI.strip()
        if uri:
            try:
                kwargs = {
                    "serverSelectionTimeoutMS": 6000,
                    "connectTimeoutMS": 6000,
                }
                if uri.startswith("mongodb+srv://") or "tls=true" in uri.lower():
                    kwargs["tlsCAFile"] = certifi.where()

                client = MongoClient(uri, **kwargs)
                client.admin.command("ping")
                self._client = client
                self._db = client[settings.DATABASE_NAME]
                self._is_mock = False
                self._connection_error = None
                self._ensure_indexes(self._db)
                logger.info("Connected to MongoDB database '%s'.", settings.DATABASE_NAME)
                return self._db
            except PyMongoError as exc:
                safe_err = _sanitize_db_error(str(exc))
                self._connection_error = safe_err
                logger.error("Failed to connect to configured MongoDB URI: %s", safe_err)
                # Never silently fall back to mongomock when a real MONGODB_URI is configured
                hint = ""
                if "TLSV1_ALERT_INTERNAL_ERROR" in safe_err or "SSL handshake failed" in safe_err:
                    hint = (
                        " Check MongoDB Atlas Network Access (IP Access List) to ensure your current IP is allowlisted."
                    )
                raise DatabaseUnavailableError(
                    f"Could not connect to the configured MongoDB database.{hint}"
                ) from exc

        if settings.ALLOW_LOCAL_DB_FALLBACK:
            import mongomock

            logger.warning(
                "MONGODB_URI is unset; using in-memory mongomock fallback database. Configure MONGODB_URI for persistent MongoDB Atlas storage."
            )
            self._client = mongomock.MongoClient()
            self._db = self._client[settings.DATABASE_NAME]
            self._is_mock = True
            self._connection_error = None
            self._ensure_indexes(self._db)
            return self._db

        raise DatabaseUnavailableError(
            "MONGODB_URI is not configured and ALLOW_LOCAL_DB_FALLBACK is false."
        )

    def set_test_db(self, db: Database, is_mock: bool = True) -> None:
        self._db = db
        self._is_mock = is_mock
        self._connection_error = None
        self._ensure_indexes(db)

    def get_db(self) -> Database:
        if self._db is None:
            return self.connect()
        return self._db

    @property
    def is_mock(self) -> bool:
        return self._is_mock

    @property
    def is_connected(self) -> bool:
        return self._db is not None and not self._is_mock

    @property
    def connection_error(self) -> Optional[str]:
        return self._connection_error

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None
        self._db = None

    @staticmethod
    def _ensure_indexes(db: Database) -> None:
        try:
            db["users"].create_index([("email", ASCENDING)], unique=True)
            db["research_projects"].create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
            db["papers"].create_index([("user_id", ASCENDING), ("project_id", ASCENDING)])
            db["papers"].create_index([("project_id", ASCENDING), ("doi", ASCENDING)])
            db["summaries"].create_index([("project_id", ASCENDING), ("paper_id", ASCENDING)])
            db["comparisons"].create_index([("project_id", ASCENDING), ("created_at", DESCENDING)])
            db["research_gaps"].create_index([("project_id", ASCENDING), ("created_at", DESCENDING)])
            db["literature_surveys"].create_index([("project_id", ASCENDING), ("created_at", DESCENDING)])
            db["chat_sessions"].create_index([("user_id", ASCENDING), ("project_id", ASCENDING), ("updated_at", DESCENDING)])
            db["peer_reviews"].create_index([("project_id", ASCENDING), ("paper_id", ASCENDING)])
            db["reports"].create_index([("project_id", ASCENDING), ("created_at", DESCENDING)])
            db["activity_logs"].create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
        except Exception as exc:
            logger.warning("Index creation warning: %s", exc)


db_manager = DatabaseManager()


def get_database() -> Database:
    return db_manager.get_db()
