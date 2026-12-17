from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from app.api.deps import get_current_user, log_activity, serialize_doc
from app.core.database import get_database
from app.core.security import (
    create_access_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.models.schemas import AuthResponse, UserLoginRequest, UserRegisterRequest, UserResponse

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, db: Database = Depends(get_database)):
    email = payload.email.strip().lower()
    pw_err = validate_password_strength(payload.password)
    if pw_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=pw_err)

    existing = db["users"].find_one({"email": email})
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    now = datetime.now(timezone.utc).isoformat()
    doc = {
        "name": payload.name.strip(),
        "email": email,
        "password_hash": hash_password(payload.password),
        "preferences": {
            "preferred_ai_provider": "gemini",
            "default_citation_style": "APA",
            "default_search_limit": 10,
            "rag_chunk_size": 1000,
            "rag_chunk_overlap": 150,
        },
        "created_at": now,
    }
    try:
        res = db["users"].insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user_id = str(res.inserted_id)
    token = create_access_token(user_id, {"email": email})
    log_activity(db, user_id=user_id, project_id=None, action="register", description="Created researcher account")
    return AuthResponse(
        access_token=token,
        user=UserResponse(id=user_id, name=doc["name"], email=email, created_at=now),
    )


@router.post("/login", response_model=AuthResponse)
def login(payload: UserLoginRequest, db: Database = Depends(get_database)):
    email = payload.email.strip().lower()
    user = db["users"].find_one({"email": email})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    user_id = str(user["_id"])
    token = create_access_token(user_id, {"email": email})
    return AuthResponse(
        access_token=token,
        user=UserResponse(
            id=user_id,
            name=user["name"],
            email=user["email"],
            created_at=user.get("created_at", ""),
        ),
    )


@router.get("/me")
def get_me(current_user: Dict[str, Any] = Depends(get_current_user)):
    safe_user = serialize_doc(current_user)
    safe_user.pop("password_hash", None)
    return safe_user
