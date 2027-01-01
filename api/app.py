"""Read-only API bridge for the React CMS shell during migration."""
from __future__ import annotations

import sqlite3
from threading import Lock
from time import monotonic

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from db import get_connection

app = FastAPI(title="Campus CMS API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)

# Counting every row in every table is expensive on larger college databases.
# Cache the aggregate for a short period to prevent repeated dashboard refreshes
# from repeatedly scanning the same tables.
_OVERVIEW_CACHE_SECONDS = 10.0
_overview_cache: tuple[float, dict] | None = None
_overview_lock = Lock()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "campus-cms-api"}


@app.get("/api/overview")
def overview(refresh: bool = False) -> dict:
    """Return aggregate counts only; no student or staff personal data is exposed."""
    global _overview_cache

    with _overview_lock:
        now = monotonic()
        if (
            not refresh
            and _overview_cache is not None
            and now - _overview_cache[0] < _OVERVIEW_CACHE_SECONDS
        ):
            return dict(_overview_cache[1])

        connection = get_connection()
        try:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master "
                    "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            }
            records = 0
            for table in tables:
                quoted = '"' + table.replace('"', '""') + '"'
                try:
                    records += int(
                        connection.execute(
                            "SELECT COUNT(*) FROM " + quoted
                        ).fetchone()[0]
                    )
                except sqlite3.DatabaseError:
                    continue

            result = {
                "database": "connected",
                "tables": len(tables),
                "records": records,
            }
            _overview_cache = (monotonic(), result)
            return dict(result)
        finally:
            connection.close()
