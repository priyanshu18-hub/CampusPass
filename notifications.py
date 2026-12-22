"""In-app smart notifications for CampusPass."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.db import get_connection


def create_notification(
    profile_id: int,
    title: str,
    message: str,
    category: str = "info",
    db_path: Path | None = None,
) -> int:
    """Insert an in-app notification for a user."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO notifications (profile_id, title, message, category, is_read)
            VALUES (?, ?, ?, ?, 0)
            """,
            (profile_id, title.strip(), message.strip(), category),
        )
        return int(cur.lastrowid)


def list_notifications(
    profile_id: int, unread_only: bool = False, db_path: Path | None = None
) -> list[dict[str, Any]]:
    """Return notifications for a user, newest first."""
    sql = "SELECT * FROM notifications WHERE profile_id = ?"
    if unread_only:
        sql += " AND is_read = 0"
    sql += " ORDER BY created_at DESC, id DESC LIMIT 50"
    with get_connection(db_path) as conn:
        return [dict(r) for r in conn.execute(sql, (profile_id,)).fetchall()]


def mark_notifications_read(profile_id: int, db_path: Path | None = None) -> None:
    """Mark all notifications for a user as read."""
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE profile_id = ?",
            (profile_id,),
        )
