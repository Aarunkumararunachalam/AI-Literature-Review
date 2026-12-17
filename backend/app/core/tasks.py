from datetime import datetime, timezone
import threading
import uuid
from typing import Any, Dict, Optional


class TaskTracker:
    """Thread-safe in-memory background task status registry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tasks: Dict[str, Dict[str, Any]] = {}

    def create_task(self, user_id: str, task_type: str, description: str) -> str:
        task_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._tasks[task_id] = {
                "task_id": task_id,
                "user_id": user_id,
                "task_type": task_type,
                "description": description,
                "status": "pending",
                "progress": 0,
                "result": None,
                "error": None,
                "created_at": now,
                "updated_at": now,
            }
        return task_id

    def update_task(
        self,
        task_id: str,
        *,
        status: Optional[str] = None,
        progress: Optional[int] = None,
        result: Any = None,
        error: Optional[str] = None,
    ) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            if status is not None:
                task["status"] = status
            if progress is not None:
                task["progress"] = max(0, min(100, progress))
            if result is not None:
                task["result"] = result
            if error is not None:
                task["error"] = error
            task["updated_at"] = datetime.now(timezone.utc).isoformat()

    def get_task(self, task_id: str, user_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or task["user_id"] != user_id:
                return None
            return dict(task)


task_tracker = TaskTracker()
