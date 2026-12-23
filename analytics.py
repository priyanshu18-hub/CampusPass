"""Dashboard analytics, percentage calculations, and Excel export."""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

import pandas as pd

from app.auth import require_role
from app.db import get_connection


def get_student_dashboard_data(
    student_user: dict[str, Any] | None, db_path: Path | None = None
) -> dict[str, Any]:
    """Return student-scoped subjects, biometric status, history, and per-subject percentages."""
    student = require_role(student_user, "student")
    sid = student["profile_id"]

    with get_connection(db_path) as conn:
        face_enrolled = (
            conn.execute(
                "SELECT 1 FROM face_profiles WHERE student_profile_id = ?", (sid,)
            ).fetchone()
            is not None
        )
        voice_enrolled = (
            conn.execute(
                "SELECT 1 FROM voice_profiles WHERE student_profile_id = ?", (sid,)
            ).fetchone()
            is not None
        )

        subjects = conn.execute(
            """
            SELECT s.id, s.name, s.code
            FROM enrollments e
            JOIN subjects s ON s.id = e.subject_id
            WHERE e.student_profile_id = ?
            ORDER BY s.code
            """,
            (sid,),
        ).fetchall()

        per_subject: list[dict[str, Any]] = []
        for subj in subjects:
            conducted = conn.execute(
                "SELECT COUNT(*) FROM attendance_sessions WHERE subject_id = ?",
                (subj["id"],),
            ).fetchone()[0]
            attended = conn.execute(
                """
                SELECT COUNT(*) FROM attendance_records
                WHERE subject_id = ? AND student_profile_id = ? AND status = 'PRESENT'
                """,
                (subj["id"], sid),
            ).fetchone()[0]
            pct = round((attended / conducted) * 100.0, 2) if conducted > 0 else 0.0
            per_subject.append(
                {
                    "subject_id": subj["id"],
                    "code": subj["code"],
                    "name": subj["name"],
                    "conducted": conducted,
                    "attended": attended,
                    "percentage": pct,
                }
            )

        history = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ar.id, s.code AS subject_code, s.name AS subject_name,
                       ar.marked_date, ar.marked_time, ar.status, ar.distance_meters,
                       ar.face_result, ar.voice_result, ar.risk_score
                FROM attendance_records ar
                JOIN subjects s ON s.id = ar.subject_id
                WHERE ar.student_profile_id = ?
                ORDER BY ar.created_at DESC
                """,
                (sid,),
            ).fetchall()
        ]

    return {
        "face_enrolled": face_enrolled,
        "voice_enrolled": voice_enrolled,
        "per_subject": per_subject,
        "history": history,
    }


def get_teacher_dashboard_data(
    teacher_user: dict[str, Any] | None, db_path: Path | None = None
) -> dict[str, Any]:
    """Return teacher-scoped subjects, active sessions, counts, and review queue."""
    teacher = require_role(teacher_user, "teacher")
    tid = teacher["profile_id"]

    with get_connection(db_path) as conn:
        subjects = [
            dict(r)
            for r in conn.execute(
                """
                SELECT s.*,
                       (SELECT COUNT(*) FROM enrollments e WHERE e.subject_id = s.id) AS enrolled_count
                FROM subjects s
                WHERE s.teacher_profile_id = ?
                ORDER BY s.created_at DESC
                """,
                (tid,),
            ).fetchall()
        ]
        active_sessions = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ses.*, s.name AS subject_name, s.code AS subject_code,
                       (SELECT COUNT(*) FROM attendance_records ar WHERE ar.session_id = ses.id AND ar.status = 'PRESENT') AS present_count,
                       (SELECT COUNT(*) FROM attendance_records ar WHERE ar.session_id = ses.id AND ar.status = 'REVIEW') AS review_count
                FROM attendance_sessions ses
                JOIN subjects s ON s.id = ses.subject_id
                WHERE ses.teacher_profile_id = ? AND ses.status = 'active'
                ORDER BY ses.started_at DESC
                """,
                (tid,),
            ).fetchall()
        ]
        records = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ar.*, p.full_name AS student_name, st.student_id AS student_code,
                       s.code AS subject_code, s.name AS subject_name
                FROM attendance_records ar
                JOIN profiles p ON p.id = ar.student_profile_id
                JOIN students st ON st.profile_id = ar.student_profile_id
                JOIN subjects s ON s.id = ar.subject_id
                WHERE ar.teacher_profile_id = ?
                ORDER BY ar.created_at DESC
                """,
                (tid,),
            ).fetchall()
        ]

    counts = {
        "present": sum(1 for r in records if r["status"] == "PRESENT"),
        "review": sum(1 for r in records if r["status"] == "REVIEW"),
        "rejected": sum(1 for r in records if r["status"] == "REJECTED"),
        "inside": sum(1 for r in records if str(r["location_result"]).startswith("INSIDE")),
        "face_ok": sum(1 for r in records if str(r["face_result"]).startswith("PASS")),
        "voice_ok": sum(1 for r in records if str(r["voice_result"]).startswith("PASS")),
    }
    review_queue = [r for r in records if r["status"] == "REVIEW"]

    return {
        "subjects": subjects,
        "active_sessions": active_sessions,
        "records": records,
        "counts": counts,
        "review_queue": review_queue,
    }


def export_attendance_excel(
    teacher_user: dict[str, Any] | None,
    subject_id: int | None = None,
    db_path: Path | None = None,
) -> bytes:
    """Export teacher's attendance records to an Excel (.xlsx) workbook."""
    data = get_teacher_dashboard_data(teacher_user, db_path=db_path)
    rows = data["records"]
    if subject_id is not None:
        rows = [r for r in rows if r["subject_id"] == subject_id]

    df = pd.DataFrame(rows)
    if df.empty:
        df = pd.DataFrame(
            columns=[
                "id",
                "subject_code",
                "subject_name",
                "student_code",
                "student_name",
                "marked_date",
                "marked_time",
                "status",
                "distance_meters",
                "risk_score",
            ]
        )

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Attendance")
    return buf.getvalue()


def calculate_shortage_prediction(
    conducted: int, attended: int, target_pct: float = 75.0
) -> dict[str, Any]:
    """Calculate classes needed to reach target_pct or classes that can be missed."""
    if conducted <= 0:
        return {
            "current_pct": 0.0,
            "target_pct": target_pct,
            "status": "NO_CLASSES",
            "classes_to_attend": 0,
            "classes_can_miss": 0,
            "assumption": "No classes conducted yet.",
        }

    current_pct = round((attended / conducted) * 100.0, 2)
    t = target_pct / 100.0
    classes_to_attend = 0
    classes_can_miss = 0

    if current_pct < target_pct and t < 1.0:
        # (attended + x) / (conducted + x) >= t  =>  x >= (t*conducted - attended) / (1 - t)
        needed = (t * conducted - attended) / (1.0 - t)
        classes_to_attend = max(0, math.ceil(needed))
        status = "SHORTAGE"
    else:
        # attended / (conducted + y) >= t  =>  y <= attended/t - conducted
        if t > 0:
            missable = (attended / t) - conducted
            classes_can_miss = max(0, math.floor(missable))
        status = "WARNING" if current_pct < (target_pct + 5.0) else "SAFE"

    return {
        "current_pct": current_pct,
        "target_pct": target_pct,
        "status": status,
        "classes_to_attend": classes_to_attend,
        "classes_can_miss": classes_can_miss,
        "assumption": f"Assumes all upcoming classes are counted equally toward {target_pct:.0f}% target.",
    }
