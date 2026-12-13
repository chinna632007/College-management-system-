"""PostgreSQL configuration loading and connection helpers for CMS."""

from collections.abc import Mapping
import os
from pathlib import Path
import sys
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from dotenv import load_dotenv
import psycopg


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


def build_connection_params(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Parse PostgreSQL connection settings from URL, username, and password."""
    source = os.environ if env is None else env

    raw_url = (source.get("DB_URL") or source.get("DATABASE_URL") or "").strip()
    if not raw_url:
        raise ValueError("Missing DB_URL (or DATABASE_URL).")

    normalized_url = raw_url if "://" in raw_url else f"postgresql://{raw_url}"
    parsed = urlsplit(normalized_url)
    if parsed.scheme not in ("postgres", "postgresql"):
        raise ValueError(f"Unsupported database URL scheme: {parsed.scheme}")
    if not parsed.hostname:
        raise ValueError("Database URL must include a host.")

    user = (source.get("DB_USER") or "").strip() or unquote(parsed.username or "")
    raw_password = source.get("DB_PASSWORD")
    password = raw_password if raw_password not in (None, "") else unquote(parsed.password or "")

    if not user:
        raise ValueError("Missing DB_USER (or username in DB_URL).")
    if not password:
        raise ValueError("Missing DB_PASSWORD (or password in DB_URL).")

    dbname = parsed.path.lstrip("/") or (source.get("DB_NAME") or "").strip() or "postgres"
    params: dict[str, Any] = {
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "dbname": dbname,
        "user": user,
        "password": password,
    }

    query = parse_qs(parsed.query)
    sslmode = (source.get("DB_SSLMODE") or "").strip() or (query.get("sslmode") or [""])[0]
    if sslmode:
        params["sslmode"] = sslmode

    return params


def get_connection(connect_timeout: int = 5) -> psycopg.Connection:
    """Open a PostgreSQL connection using .env / environment settings."""
    load_env()
    params = build_connection_params()
    return psycopg.connect(**params, connect_timeout=connect_timeout)


def check_connection(connect_timeout: int = 3) -> tuple[bool, str]:
    """Verify PostgreSQL connectivity and return (ok, safe_status_message)."""
    load_env()
    try:
        params = build_connection_params()
    except ValueError as exc:
        return False, f"Not configured ({exc})"

    target = f"{params['host']}:{params['port']}/{params['dbname']}"
    try:
        with psycopg.connect(**params, connect_timeout=connect_timeout) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True, f"Connected ({target})"
    except psycopg.Error as exc:
        detail = str(exc).splitlines()[0] if str(exc) else "connection error"
        return False, f"Connection failed ({target}): {detail}"
