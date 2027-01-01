"""Read-only API bridge for the React CMS shell during migration."""
from __future__ import annotations
import sqlite3
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from db import get_connection

app = FastAPI(title="Campus CMS API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "OPTIONS"], allow_headers=["*"])

@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "campus-cms-api"}

@app.get("/api/overview")
def overview() -> dict:
    """Return aggregate counts only; no student or staff personal data is exposed."""
    connection = get_connection()
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        records = 0
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            try:
                records += int(connection.execute("SELECT COUNT(*) FROM " + quoted).fetchone()[0])
            except sqlite3.DatabaseError:
                continue
        return {"database": "connected", "tables": len(tables), "records": records}
    finally:
        connection.close()
