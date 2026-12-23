"""Hash-chained audit log and teacher review/override actions."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.auth import require_role
from app.db import get_connection


class AuditError(ValueError):
    """Raised on invalid review/audit operations."""


GENESIS_HASH = "0" * 64


def _compute_hash(prev_hash: str, actor_id: int | None, action: str, details: str, created_at: str) -> str:
    payload = f"{prev_hash}|{actor_id or ''}|{action}|{details}|{created_at}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def append_audit(
    actor_profile_id: int | None,
    action: str,
    details: str,
    db_path: Path | None = None,
) -> str:
    """Append a hash-chained entry to audit_log and return its entry_hash."""
    created_at = datetime.now(timezone.utc).isoformat()
    with get_connection(db_path) as conn:
        last = conn.execute("SELECT entry_hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev_hash = last["entry_hash"] if last else GENESIS_HASH
        entry_hash = _compute_hash(prev_hash, actor_profile_id, action, details, created_at)
        conn.execute(
            """
            INSERT INTO audit_log (actor_profile_id, action, details, prev_hash, entry_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (actor_profile_id, action, details, prev_hash, entry_hash, created_at),
        )
    return entry_hash


def verify_audit_chain(db_path: Path | None = None) -> tuple[bool, str]:
    """Verify the integrity of the entire hash-chained audit_log."""
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id ASC").fetchall()

    expected_prev = GENESIS_HASH
    for r in rows:
        if r["prev_hash"] != expected_prev:
            return False, f"Broken prev_hash link at audit_log id={r['id']}"
        recomputed = _compute_hash(
            r["prev_hash"], r["actor_profile_id"], r["action"], r["details"], r["created_at"]
        )
        if r["entry_hash"] != recomputed:
            return False, f"Tampered entry_hash detected at audit_log id={r['id']}"
        expected_prev = r["entry_hash"]
    return True, f"Verified {len(rows)} audit entries"


def review_attendance_record(
    teacher_user: dict[str, Any] | None,
    record_id: int,
    decision: str,
    reason: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Approve or reject a REVIEW attendance record with a mandatory reason."""
    teacher = require_role(teacher_user, "teacher")
    if decision not in ("APPROVED", "REJECTED"):
        raise AuditError("Decision must be APPROVED or REJECTED.")
    reason_clean = reason.strip()
    if len(reason_clean) < 3:
        raise AuditError("A mandatory reason (at least 3 characters) is required.")

    new_status = "PRESENT" if decision == "APPROVED" else "REJECTED"
    with get_connection(db_path) as conn:
        rec = conn.execute(
            "SELECT id, teacher_profile_id FROM attendance_records WHERE id = ?",
            (record_id,),
        ).fetchone()
        if rec is None or rec["teacher_profile_id"] != teacher["profile_id"]:
            raise AuditError("Attendance record not found or not owned by you.")

        conn.execute(
            "UPDATE attendance_records SET status = ? WHERE id = ?",
            (new_status, record_id),
        )
        conn.execute(
            """
            INSERT INTO review_actions (attendance_record_id, teacher_profile_id, decision, reason)
            VALUES (?, ?, ?, ?)
            """,
            (record_id, teacher["profile_id"], decision, reason_clean),
        )

    append_audit(
        teacher["profile_id"],
        f"REVIEW_{decision}",
        f"record_id={record_id}; reason={reason_clean}",
        db_path=db_path,
    )
    return {"record_id": record_id, "status": new_status, "decision": decision}


def correct_attendance_record(
    teacher_user: dict[str, Any] | None,
    record_id: int,
    new_status: str,
    reason: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Correct an attendance record with mandatory reason and full history."""
    teacher = require_role(teacher_user, "teacher")
    if new_status not in ("PRESENT", "REVIEW", "REJECTED"):
        raise AuditError("Status must be PRESENT, REVIEW, or REJECTED.")
    reason_clean = reason.strip()
    if len(reason_clean) < 3:
        raise AuditError("A mandatory correction reason (at least 3 characters) is required.")

    with get_connection(db_path) as conn:
        rec = conn.execute(
            "SELECT id, teacher_profile_id, student_profile_id, status FROM attendance_records WHERE id = ?",
            (record_id,),
        ).fetchone()
        if rec is None or rec["teacher_profile_id"] != teacher["profile_id"]:
            raise AuditError("Attendance record not found or not owned by you.")
        old_status = rec["status"]
        conn.execute("UPDATE attendance_records SET status = ? WHERE id = ?", (new_status, record_id))
        conn.execute(
            """
            INSERT INTO attendance_corrections
                (attendance_record_id, teacher_profile_id, old_status, new_status, reason)
            VALUES (?, ?, ?, ?, ?)
            """,
            (record_id, teacher["profile_id"], old_status, new_status, reason_clean),
        )

    append_audit(
        teacher["profile_id"],
        "ATTENDANCE_CORRECTION",
        f"record_id={record_id}; {old_status}->{new_status}; reason={reason_clean}",
        db_path=db_path,
    )
    return {"record_id": record_id, "old_status": old_status, "new_status": new_status}
