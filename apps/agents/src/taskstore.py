"""
GrowAds Painel — In-Memory Task Store
=============================================
Tracks background article generation tasks.
Each task holds status, progress events, and final result.

For production: swap with Redis/PostgreSQL-backed store.
"""

import asyncio
import time
import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class TaskRecord:
    """A single background task."""
    task_id: str
    status: str = "pending"  # pending, running, done, failed
    topic: str = ""
    niche: str = ""
    uid: str = ""  # Owner UID for tenant isolation
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    progress: list[dict[str, Any]] = field(default_factory=list)
    result: dict[str, Any] | None = None
    error: str | None = None


class TaskStore:
    """Thread-safe in-memory task store."""

    def __init__(self, max_tasks: int = 100):
        self._tasks: dict[str, TaskRecord] = {}
        self._max_tasks = max_tasks
        self._lock = asyncio.Lock()

    async def create(self, task_id: str, topic: str, niche: str = "", uid: str = "") -> TaskRecord:
        async with self._lock:
            # Só sai tarefa terminada; com todas ativas, a lista passa do limite.
            excess = len(self._tasks) - self._max_tasks + 1
            if excess > 0:
                finished = sorted(
                    (t for t in self._tasks.values() if t.status in ("done", "failed")),
                    key=lambda t: t.created_at,
                )
                for old in finished[:excess]:
                    del self._tasks[old.task_id]

            task = TaskRecord(task_id=task_id, topic=topic, niche=niche, uid=uid)
            self._tasks[task_id] = task
            return task

    async def get(self, task_id: str) -> TaskRecord | None:
        return self._tasks.get(task_id)

    async def update_status(self, task_id: str, status: str) -> None:
        task = self._tasks.get(task_id)
        if task:
            task.status = status
            task.updated_at = time.time()

    async def add_progress(self, task_id: str, event: dict[str, Any]) -> None:
        task = self._tasks.get(task_id)
        if task:
            task.progress.append(event)
            task.updated_at = time.time()

    async def set_result(self, task_id: str, result: dict[str, Any]) -> None:
        task = self._tasks.get(task_id)
        if task:
            task.status = "done"
            task.result = result
            task.updated_at = time.time()

    async def set_error(self, task_id: str, error: str) -> None:
        task = self._tasks.get(task_id)
        if task:
            task.status = "failed"
            task.error = error
            task.updated_at = time.time()

    async def list_tasks(self, limit: int = 20, uid: str = "") -> list[TaskRecord]:
        if uid:
            tasks = sorted(
                [t for t in self._tasks.values() if t.uid == uid],
                key=lambda t: t.created_at, reverse=True,
            )
        else:
            tasks = sorted(self._tasks.values(), key=lambda t: t.created_at, reverse=True)
        return tasks[:limit]


# Singleton
task_store = TaskStore()
