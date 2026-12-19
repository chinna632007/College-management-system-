"""SQLite configuration loading and connection helpers for CMS.

The app keeps its data in one local SQLite file (``cms.db`` by default), so there
is no database server to install or configure.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys

from dotenv import load_dotenv


DEFAULT_DB_NAME = "cms.db"


def app_base_dir() -> Path:
    """Folder that holds the app: next to the frozen executable, or the project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_env_file() -> Path | None:
    """Locate .env next to the frozen executable, project root, or cwd."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / ".env")
    candidates.append(Path(__file__).resolve().parent / ".env")
    candidates.append(Path.cwd() / ".env")

    for path in candidates:
        if path.is_file():
            return path
    return None


def load_env() -> Path | None:
    """Load environment variables from the nearest .env file if present."""
    env_file = find_env_file()
    if env_file is not None:
        load_dotenv(dotenv_path=env_file, override=False)
    return env_file


def get_db_path(env: Mapping[str, str] | None = None) -> Path:
    """Return the SQLite file path: DB_PATH if set, otherwise cms.db next to the app.

    A relative DB_PATH is resolved against the app folder, not the current directory.
    """
    source = os.environ if env is None else env
    raw_path = (source.get("DB_PATH") or "").strip()
    path = Path(raw_path).expanduser() if raw_path else Path(DEFAULT_DB_NAME)
    if not path.is_absolute():
        path = app_base_dir() / path
    return path


def get_connection(connect_timeout: int = 5) -> sqlite3.Connection:
    """Open the SQLite database (creating the file on first use).

    Callers own the connection and should close it; each thread should open its own.
    """
    load_env()
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path, timeout=connect_timeout)


def check_connection(connect_timeout: int = 3) -> tuple[bool, str]:
    """Verify the database can be opened and return (ok, status_message)."""
    load_env()
    path = get_db_path()
    try:
        with closing(get_connection(connect_timeout)) as conn:
            conn.execute("SELECT 1").fetchone()
        return True, f"Connected ({path})"
    except (sqlite3.Error, OSError) as exc:
        detail = str(exc).splitlines()[0] if str(exc) else "connection error"
        return False, f"Connection failed ({path}): {detail}"
