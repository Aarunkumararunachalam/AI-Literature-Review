from datetime import datetime, timezone
from typing import Any, Dict, Optional

from bson import ObjectId
from bson.errors import InvalidId
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.database import Database

from app.core.database import get_database
from app.core.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def parse_object_id(raw_id: str, entity_name: str = "resource") -> ObjectId:
    try:
        return ObjectId(raw_id)
    except (InvalidId, TypeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {entity_name} identifier.",
        )


def serialize_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(doc)
    if "_id" in out:
        out["id"] = str(out.pop("_id"))
    for k, v in list(out.items()):
        if isinstance(v, ObjectId):
            out[k] = str(v)
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
    return out


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Database = Depends(get_database),
) -> Dict[str, Any]:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Bearer token.",
        )
    payload = decode_access_token(credentials.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )
    user_oid = parse_object_id(payload["sub"], "user")
    user = db["users"].find_one({"_id": user_oid})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
        )
    return user


def get_owned_project(
    project_id: str,
    current_user: Dict[str, Any],
    db: Database,
) -> Dict[str, Any]:
    project_oid = parse_object_id(project_id, "project")
    project = db["research_projects"].find_one({"_id": project_oid})
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research project not found.")
    if str(project["user_id"]) != str(current_user["_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this research project.",
        )
    return project


def get_owned_paper(
    paper_id: str,
    current_user: Dict[str, Any],
    db: Database,
) -> Dict[str, Any]:
    paper_oid = parse_object_id(paper_id, "paper")
    paper = db["papers"].find_one({"_id": paper_oid})
    if not paper:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found.")
    if str(paper["user_id"]) != str(current_user["_id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this paper.",
        )
    return paper


def log_activity(
    db: Database,
    *,
    user_id: str,
    project_id: Optional[str],
    action: str,
    description: str,
) -> None:
    try:
        db["activity_logs"].insert_one(
            {
                "user_id": user_id,
                "project_id": project_id,
                "action": action,
                "description": description,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )
    except Exception:
        pass
