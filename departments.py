"""Department management (Institution -> Department -> Teacher -> Subject -> Students)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from app.auth import require_role
from app.db import get_connection


class DepartmentError(ValueError):
    """Raised on invalid department operations."""


def create_department(
    admin_user: dict[str, Any] | None,
    name: str,
    code: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create a department (sys_admin only)."""
    require_role(admin_user, "sys_admin")
    name_clean = name.strip()
    code_clean = code.strip().upper()
    if len(name_clean) < 2 or len(code_clean) < 2:
        raise DepartmentError("Department name and code must be at least 2 characters.")
    try:
        with get_connection(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO departments (name, code) VALUES (?, ?)",
                (name_clean, code_clean),
            )
            return {"id": cur.lastrowid, "name": name_clean, "code": code_clean}
    except sqlite3.IntegrityError as exc:
        raise DepartmentError("Department name or code already exists.") from exc


def list_departments(db_path: Path | None = None) -> list[dict[str, Any]]:
    """Return all departments."""
    with get_connection(db_path) as conn:
        return [
            dict(r)
            for r in conn.execute("SELECT * FROM departments ORDER BY code ASC").fetchall()
        ]
