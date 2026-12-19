"""SQLite storage for the timetable workspace and saved schedules.

The timetable setup (term, slots, rooms, classes, subjects, teachers, fixed events)
is kept as one JSON document, and every saved schedule is a row with its sessions
as JSON text. The tables are created automatically on first use.

Reads happen once at startup. Writes are queued and executed on a background
thread, so the Tk window never waits on the database.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import fields, is_dataclass
from datetime import time
import json
import logging
import threading
import types
from typing import Any, Union, get_args, get_origin, get_type_hints

from timetable.models import SavedScheduleSummary, ScheduledSession
from timetable.service import WorkspaceDataset


logger = logging.getLogger(__name__)


# ----------------------------------------------------------------------
# JSON conversion for the frozen dataclasses (times become "HH:MM:SS")
# ----------------------------------------------------------------------
def _encode(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _encode(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, time):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _encode(item) for key, item in value.items()}
    return value


def _decode(target_type: Any, value: Any) -> Any:
    if value is None:
        return None
    origin = get_origin(target_type)
    if origin is Union or origin is types.UnionType:
        options = [arg for arg in get_args(target_type) if arg is not type(None)]
        return _decode(options[0], value)
    if origin is tuple:
        args = get_args(target_type)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_decode(args[0], item) for item in value)
        return tuple(_decode(arg, item) for arg, item in zip(args, value))
    if target_type is time:
        return time.fromisoformat(value)
    if isinstance(target_type, type) and is_dataclass(target_type):
        hints = get_type_hints(target_type)
        kwargs = {
            f.name: _decode(hints[f.name], value[f.name])
            for f in fields(target_type)
            if f.name in value
        }
        return target_type(**kwargs)
    return value


def dataset_to_json(dataset: WorkspaceDataset) -> dict[str, Any]:
    """Convert the editable setup data to JSON-friendly values.

    Saved-schedule summaries are stored in their own table, so they are left out.
    """
    data = _encode(dataset)
    data.pop("schedules", None)
    return data


def dataset_from_json(data: dict[str, Any]) -> WorkspaceDataset:
    return _decode(WorkspaceDataset, {**data, "schedules": []})


def sessions_to_json(sessions: Iterable[ScheduledSession]) -> list[dict[str, Any]]:
    return [_encode(session) for session in sessions]


def sessions_from_json(data: Iterable[dict[str, Any]]) -> tuple[ScheduledSession, ...]:
    return tuple(_decode(ScheduledSession, item) for item in data)


# ----------------------------------------------------------------------
# Background writer
# ----------------------------------------------------------------------
class _BackgroundWriter:
    """Runs database writes on one background thread.

    Submitting a task under a key that is still waiting replaces the older task,
    so rapid edits only write the latest state.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending: dict[str, Callable[[], None]] = {}
        self._wake = threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        threading.Thread(target=self._run, name="cms-db-writer", daemon=True).start()

    def submit(self, key: str, task: Callable[[], None]) -> None:
        with self._lock:
            self._pending[key] = task
            self._idle.clear()
        self._wake.set()

    def flush(self, timeout: float = 10.0) -> bool:
        """Wait until every queued write has finished. Returns False on timeout."""
        return self._idle.wait(timeout)

    def _run(self) -> None:
        while True:
            self._wake.wait()
            while True:
                with self._lock:
                    if not self._pending:
                        self._wake.clear()
                        self._idle.set()
                        break
                    key = next(iter(self._pending))
                    task = self._pending.pop(key)
                try:
                    task()
                except Exception:
                    logger.exception("Background save %r failed", key)


# ----------------------------------------------------------------------
# SQLite store
# ----------------------------------------------------------------------
_CREATE_WORKSPACE_TABLE = """
CREATE TABLE IF NOT EXISTS timetable_workspace (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    data        TEXT NOT NULL,
    updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""

_CREATE_SCHEDULES_TABLE = """
CREATE TABLE IF NOT EXISTS timetable_schedules (
    id            INTEGER PRIMARY KEY,
    term_id       INTEGER NOT NULL,
    name          TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('draft', 'published')),
    soft_score    REAL NOT NULL DEFAULT 0,
    entry_count   INTEGER NOT NULL DEFAULT 0,
    sessions      TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    published_at  TEXT
)
"""

_UPSERT_WORKSPACE = """
INSERT INTO timetable_workspace (id, data, updated_at)
VALUES (1, ?, CURRENT_TIMESTAMP)
ON CONFLICT (id) DO UPDATE SET data = excluded.data, updated_at = CURRENT_TIMESTAMP
"""

_UPSERT_SCHEDULE = """
INSERT INTO timetable_schedules
    (id, term_id, name, status, soft_score, entry_count, sessions,
     created_at, updated_at, published_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (id) DO UPDATE SET
    term_id = excluded.term_id,
    name = excluded.name,
    status = excluded.status,
    soft_score = excluded.soft_score,
    entry_count = excluded.entry_count,
    sessions = excluded.sessions,
    created_at = excluded.created_at,
    updated_at = excluded.updated_at,
    published_at = excluded.published_at
"""


class SQLiteTimetableStore:
    """Saves and loads timetable data using a connection factory (see db.get_connection)."""

    def __init__(self, connect: Callable[[], Any]) -> None:
        self._connect = connect
        self._writer = _BackgroundWriter()
        self.last_error: str | None = None

    @contextmanager
    def _session(self) -> Iterator[Any]:
        """Open a connection, commit on success (roll back on error), always close it."""
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def ensure_schema(self) -> None:
        with self._session() as conn:
            for old_name, new_name in (
                ("cms_timetable_workspace", "timetable_workspace"),
                ("cms_timetable_schedules", "timetable_schedules"),
            ):
                old_exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (old_name,),
                ).fetchone()
                new_exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (new_name,),
                ).fetchone()
                if old_exists and new_exists:
                    raise RuntimeError(
                        f"Both legacy and renamed timetable tables exist: "
                        f"{old_name}, {new_name}"
                    )
                if old_exists:
                    conn.execute(
                        f'ALTER TABLE "{old_name}" RENAME TO "{new_name}"'
                    )
            conn.execute(_CREATE_WORKSPACE_TABLE)
            conn.execute(_CREATE_SCHEDULES_TABLE)

    # -- reads (blocking, used once at startup) ------------------------
    def load_dataset(self) -> WorkspaceDataset | None:
        with self._session() as conn:
            row = conn.execute(
                "SELECT data FROM timetable_workspace WHERE id = 1"
            ).fetchone()
        if row is None:
            return None
        return dataset_from_json(json.loads(row[0]))

    def load_schedules(
        self,
    ) -> dict[int, tuple[SavedScheduleSummary, tuple[ScheduledSession, ...]]]:
        with self._session() as conn:
            rows = conn.execute(
                "SELECT id, term_id, name, status, soft_score, entry_count, "
                "created_at, updated_at, published_at, sessions "
                "FROM timetable_schedules ORDER BY id"
            ).fetchall()
        schedules: dict[int, tuple[SavedScheduleSummary, tuple[ScheduledSession, ...]]] = {}
        for (
            schedule_id, term_id, name, status, soft_score, entry_count,
            created_at, updated_at, published_at, sessions,
        ) in rows:
            summary = SavedScheduleSummary(
                id=schedule_id,
                term_id=term_id,
                name=name,
                status=status,
                soft_score=float(soft_score),
                entry_count=entry_count,
                created_at=created_at,
                updated_at=updated_at,
                published_at=published_at,
            )
            schedules[schedule_id] = (summary, sessions_from_json(json.loads(sessions)))
        return schedules

    # -- writes (queued, never block the caller) -----------------------
    def save_dataset(self, dataset: WorkspaceDataset) -> None:
        self._writer.submit("workspace", lambda: self._write_dataset(dataset))

    def save_schedule(
        self,
        summary: SavedScheduleSummary,
        sessions: tuple[ScheduledSession, ...],
    ) -> None:
        self._writer.submit(
            f"schedule:{summary.id}",
            lambda: self._write_schedule(summary, sessions),
        )

    def flush(self, timeout: float = 10.0) -> bool:
        """Wait for queued writes, e.g. before the app exits."""
        return self._writer.flush(timeout)

    def _write_dataset(self, dataset: WorkspaceDataset) -> None:
        try:
            with self._session() as conn:
                conn.execute(_UPSERT_WORKSPACE, (json.dumps(dataset_to_json(dataset)),))
        except Exception as exc:
            self.last_error = str(exc)
            raise
        self.last_error = None

    def _write_schedule(
        self,
        summary: SavedScheduleSummary,
        sessions: tuple[ScheduledSession, ...],
    ) -> None:
        try:
            with self._session() as conn:
                conn.execute(
                    _UPSERT_SCHEDULE,
                    (
                        summary.id,
                        summary.term_id,
                        summary.name,
                        summary.status,
                        summary.soft_score,
                        summary.entry_count,
                        json.dumps(sessions_to_json(sessions)),
                        summary.created_at,
                        summary.updated_at,
                        summary.published_at,
                    ),
                )
        except Exception as exc:
            self.last_error = str(exc)
            raise
        self.last_error = None
