"""Database connection and schema initialization."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import settings

SCHEMA_PATH = settings.base_dir / "database" / "schema.sql"
MIGRATION_001_PATH = settings.base_dir / "database" / "migrations" / "001_upgrade.sql"


def is_postgres() -> bool:
    """Return True if DATABASE_URL is configured for PostgreSQL."""
    return settings.database_url.startswith(("postgres://", "postgresql://"))


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a database connection and close it on exit."""
    if is_postgres() and db_path is None:
        import psycopg

        conn = psycopg.connect(settings.database_url)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

    target = db_path or settings.sqlite_path
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    """Initialize database tables from database/schema.sql and apply migrations."""
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    mig = MIGRATION_001_PATH.read_text(encoding="utf-8") if MIGRATION_001_PATH.exists() else ""
    with get_connection(db_path) as conn:
        conn.executescript(sql)
        if mig:
            conn.executescript(mig)
        # Backward-compatible column additions for existing databases
        cols = {r[1] for r in conn.execute("PRAGMA table_info(attendance_records)").fetchall()}
        if "risk_level" not in cols:
            conn.execute("ALTER TABLE attendance_records ADD COLUMN risk_level TEXT NOT NULL DEFAULT 'LOW'")
        if "risk_reasons" not in cols:
            conn.execute("ALTER TABLE attendance_records ADD COLUMN risk_reasons TEXT NOT NULL DEFAULT '[]'")
        pcols = {r[1] for r in conn.execute("PRAGMA table_info(profiles)").fetchall()}
        if "email_verified" not in pcols:
            conn.execute("ALTER TABLE profiles ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1")


def check_db_health(db_path: Path | None = None) -> tuple[bool, str]:
    """Execute a trivial SELECT 1 query to verify database connectivity."""
    try:
        with get_connection(db_path) as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            row = cur.fetchone()
            backend = "PostgreSQL" if is_postgres() else f"SQLite ({(db_path or settings.sqlite_path).name})"
            return (row is not None and row[0] == 1), f"Connected to {backend}"
    except Exception as exc:
        return False, f"DB connection failed: {exc}"
