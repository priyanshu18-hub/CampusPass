"""Subject management, QR/typed join codes, expiry/revocation, and enrollment."""

from __future__ import annotations

import io
import secrets
import sqlite3
import string
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import qrcode

from app.auth import require_role
from app.db import get_connection


class SubjectError(ValueError):
    """Raised on invalid subject or enrollment operations."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_join_code(length: int = 8) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def create_subject(
    teacher_user: dict[str, Any] | None,
    name: str,
    code: str,
    expires_minutes: int = 60,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create a subject owned by the authenticated teacher."""
    teacher = require_role(teacher_user, "teacher")
    name_clean = name.strip()
    code_clean = code.strip().upper()
    if len(name_clean) < 2 or len(code_clean) < 2:
        raise SubjectError("Subject name and code must be at least 2 characters.")

    join_code = _new_join_code()
    expires_at = (_utc_now() + timedelta(minutes=expires_minutes)).isoformat()

    try:
        with get_connection(db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO subjects (teacher_profile_id, name, code, join_code, join_code_expires_at, join_code_revoked)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (teacher["profile_id"], name_clean, code_clean, join_code, expires_at),
            )
            subject_id = cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise SubjectError("A subject with this code already exists.") from exc

    return {
        "id": subject_id,
        "teacher_profile_id": teacher["profile_id"],
        "name": name_clean,
        "code": code_clean,
        "join_code": join_code,
        "join_code_expires_at": expires_at,
        "join_code_revoked": 0,
    }


def update_subject(
    teacher_user: dict[str, Any] | None,
    subject_id: int,
    name: str,
    code: str,
    db_path: Path | None = None,
) -> None:
    """Edit a subject owned by the authenticated teacher."""
    teacher = require_role(teacher_user, "teacher")
    name_clean = name.strip()
    code_clean = code.strip().upper()
    if len(name_clean) < 2 or len(code_clean) < 2:
        raise SubjectError("Subject name and code must be at least 2 characters.")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE subjects SET name = ?, code = ? WHERE id = ? AND teacher_profile_id = ?",
            (name_clean, code_clean, subject_id, teacher["profile_id"]),
        )
        if cur.rowcount == 0:
            raise SubjectError("Subject not found or not owned by you.")


def delete_subject(
    teacher_user: dict[str, Any] | None,
    subject_id: int,
    db_path: Path | None = None,
) -> None:
    """Delete a subject owned by the authenticated teacher."""
    teacher = require_role(teacher_user, "teacher")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM subjects WHERE id = ? AND teacher_profile_id = ?",
            (subject_id, teacher["profile_id"]),
        )
        if cur.rowcount == 0:
            raise SubjectError("Subject not found or not owned by you.")


def revoke_join_code(
    teacher_user: dict[str, Any] | None,
    subject_id: int,
    revoked: bool = True,
    db_path: Path | None = None,
) -> None:
    """Revoke or unrevoke a subject's join code."""
    teacher = require_role(teacher_user, "teacher")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE subjects SET join_code_revoked = ? WHERE id = ? AND teacher_profile_id = ?",
            (1 if revoked else 0, subject_id, teacher["profile_id"]),
        )
        if cur.rowcount == 0:
            raise SubjectError("Subject not found or not owned by you.")


def list_teacher_subjects(
    teacher_user: dict[str, Any] | None, db_path: Path | None = None
) -> list[dict[str, Any]]:
    """Return only subjects owned by this teacher."""
    teacher = require_role(teacher_user, "teacher")
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM subjects WHERE teacher_profile_id = ? ORDER BY created_at DESC",
            (teacher["profile_id"],),
        ).fetchall()
        return [dict(r) for r in rows]


def get_subject_enrolled_students(
    teacher_user: dict[str, Any] | None,
    subject_id: int,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return details of students enrolled in a subject owned by this teacher."""
    teacher = require_role(teacher_user, "teacher")
    with get_connection(db_path) as conn:
        subj = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND teacher_profile_id = ?",
            (subject_id, teacher["profile_id"]),
        ).fetchone()
        if subj is None:
            raise SubjectError("Subject not found or not owned by you.")
        rows = conn.execute(
            """
            SELECT st.student_id AS "Student ID",
                   p.full_name AS "Name",
                   p.email AS "Email",
                   st.department AS "Department",
                   st.semester AS "Semester",
                   e.enrolled_at AS "Enrolled At"
            FROM enrollments e
            JOIN profiles p ON p.id = e.student_profile_id
            JOIN students st ON st.profile_id = e.student_profile_id
            WHERE e.subject_id = ?
            ORDER BY p.full_name ASC
            """,
            (subject_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def list_student_subjects(
    student_user: dict[str, Any] | None, db_path: Path | None = None
) -> list[dict[str, Any]]:
    """Return only subjects the student is enrolled in."""
    student = require_role(student_user, "student")
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.name, s.code, s.teacher_profile_id, e.enrolled_at
            FROM enrollments e
            JOIN subjects s ON s.id = e.subject_id
            WHERE e.student_profile_id = ?
            ORDER BY e.enrolled_at DESC
            """,
            (student["profile_id"],),
        ).fetchall()
        return [dict(r) for r in rows]


def generate_join_qr_png(join_code: str) -> bytes:
    """Generate a QR code PNG encoding the join code."""
    img = qrcode.make(f"CAMPUSPASS:{join_code.strip().upper()}")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def decode_qr_from_image_bytes(image_bytes: bytes) -> str:
    """Decode a join code from QR image bytes using OpenCV QRCodeDetector."""
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise SubjectError("Could not read image for QR decoding.")
    detector = cv2.QRCodeDetector()
    data, _, _ = detector.detectAndDecode(img)
    if not data:
        raise SubjectError("No QR code detected in the image.")
    if data.startswith("CAMPUSPASS:"):
        return data.split("CAMPUSPASS:", 1)[1].strip().upper()
    return data.strip().upper()


def join_subject_by_code(
    student_user: dict[str, Any] | None,
    join_code: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Enroll a student in a subject using a valid, non-expired, non-revoked join code."""
    student = require_role(student_user, "student")
    code_clean = join_code.strip().upper()
    if not code_clean:
        raise SubjectError("Join code is required.")

    with get_connection(db_path) as conn:
        subj = conn.execute(
            "SELECT * FROM subjects WHERE join_code = ?",
            (code_clean,),
        ).fetchone()
        if subj is None:
            raise SubjectError("Invalid join code.")
        if subj["join_code_revoked"] == 1:
            raise SubjectError("This join code has been revoked by the teacher.")
        if subj["join_code_expires_at"]:
            exp = datetime.fromisoformat(subj["join_code_expires_at"])
            if exp < _utc_now():
                raise SubjectError("This join code has expired.")

        try:
            conn.execute(
                "INSERT INTO enrollments (student_profile_id, subject_id) VALUES (?, ?)",
                (student["profile_id"], subj["id"]),
            )
        except sqlite3.IntegrityError as exc:
            raise SubjectError("You are already enrolled in this subject.") from exc

    return {"subject_id": subj["id"], "name": subj["name"], "code": subj["code"]}
