"""Attendance session management and 8-gate anti-proxy verification engine."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pyotp

from app.auth import require_role
from app.config import settings
from app.db import get_connection
from app.face import FaceError, verify_face
from app.geo import GeoError, check_geofence
from app.notifications import create_notification
from app.risk import evaluate_risk
from app.voice import VoiceError, verify_voice_challenge


class AttendanceError(ValueError):
    """Raised when an attendance session or gate fails."""

    def __init__(self, message: str, receipt: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.receipt = receipt or []


def start_session(
    teacher_user: dict[str, Any] | None,
    subject_id: int,
    mode: str,
    teacher_lat: float,
    teacher_lon: float,
    radius_meters: float | None = None,
    duration_minutes: int = 15,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Start an attendance session for a subject owned by the teacher (0-10m geofence)."""
    teacher = require_role(teacher_user, "teacher")
    if mode not in ("face", "voice", "face+voice"):
        raise AttendanceError("Invalid mode. Choose face, voice, or face+voice.")
    chosen_radius = settings.default_geofence_radius_meters if radius_meters is None else float(radius_meters)
    if not (0.0 < chosen_radius <= 10.0):
        raise AttendanceError("Geofence radius must be between 0 and 10 metres (greater than 0).")

    with get_connection(db_path) as conn:
        subj = conn.execute(
            "SELECT id FROM subjects WHERE id = ? AND teacher_profile_id = ?",
            (subject_id, teacher["profile_id"]),
        ).fetchone()
        if subj is None:
            raise AttendanceError("Subject not found or not owned by you.")

        secret = pyotp.random_base32()
        now_local = datetime.now().astimezone()
        started_at = now_local.strftime("%Y-%m-%d %H:%M:%S")
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=duration_minutes)).isoformat()
        cur = conn.execute(
            """
            INSERT INTO attendance_sessions
                (subject_id, teacher_profile_id, mode, totp_secret, teacher_lat, teacher_lon, radius_meters, status, started_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            """,
            (
                subject_id,
                teacher["profile_id"],
                mode,
                secret,
                teacher_lat,
                teacher_lon,
                chosen_radius,
                started_at,
                expires_at,
            ),
        )
        session_id = cur.lastrowid

    return {
        "session_id": session_id,
        "subject_id": subject_id,
        "mode": mode,
        "totp_secret": secret,
        "radius_meters": chosen_radius,
        "expires_at": expires_at,
    }


def end_session(
    teacher_user: dict[str, Any] | None,
    session_id: int,
    db_path: Path | None = None,
) -> None:
    """End an active attendance session."""
    teacher = require_role(teacher_user, "teacher")
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE attendance_sessions
            SET status = 'ended', ended_at = datetime('now')
            WHERE id = ? AND teacher_profile_id = ?
            """,
            (session_id, teacher["profile_id"]),
        )
        if cur.rowcount == 0:
            raise AttendanceError("Session not found or not owned by you.")


def get_session_room_code(
    teacher_user: dict[str, Any] | None,
    session_id: int,
    db_path: Path | None = None,
) -> str:
    """Return the current 30-second rotating TOTP room code for the teacher."""
    teacher = require_role(teacher_user, "teacher")
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT totp_secret FROM attendance_sessions WHERE id = ? AND teacher_profile_id = ?",
            (session_id, teacher["profile_id"]),
        ).fetchone()
        if row is None:
            raise AttendanceError("Session not found or not owned by you.")
    return pyotp.TOTP(row["totp_secret"], interval=30).now()


def _bind_device(conn, student_profile_id: int, device_fingerprint: str) -> bool:
    """Bind device to student and return True if shared across multiple students."""
    fp = device_fingerprint.strip() or "unknown-device"
    conn.execute("INSERT OR IGNORE INTO devices (device_fingerprint) VALUES (?)", (fp,))
    dev_id = conn.execute(
        "SELECT id FROM devices WHERE device_fingerprint = ?", (fp,)
    ).fetchone()["id"]
    conn.execute(
        """
        INSERT INTO student_devices (student_profile_id, device_id, last_seen_at)
        VALUES (?, ?, datetime('now'))
        ON CONFLICT(student_profile_id, device_id) DO UPDATE SET last_seen_at = datetime('now')
        """,
        (student_profile_id, dev_id),
    )
    count = conn.execute(
        "SELECT COUNT(DISTINCT student_profile_id) AS c FROM student_devices WHERE device_id = ?",
        (dev_id,),
    ).fetchone()["c"]
    return count > 1


def submit_attendance(
    student_user: dict[str, Any] | None,
    *,
    session_id: int,
    room_code: str,
    device_fingerprint: str,
    gps_dict: dict[str, Any] | None,
    face_image_bytes: bytes | None = None,
    voice_challenge_id: int | None = None,
    voice_audio_bytes: bytes | None = None,
    voice_typed_code: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Run all 8 ordered anti-proxy gates and record attendance only if all required gates pass."""
    student = require_role(student_user, "student")
    receipt: list[dict[str, Any]] = []

    with get_connection(db_path) as conn:
        # Gate 1: Session active and not expired
        sess = conn.execute(
            "SELECT * FROM attendance_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if sess is None or sess["status"] != "active":
            receipt.append({"gate": "1. Session active", "passed": False, "detail": "Session not active"})
            raise AttendanceError("Session is not active.", receipt)
        if datetime.fromisoformat(sess["expires_at"]) < datetime.now(timezone.utc):
            receipt.append({"gate": "1. Session active", "passed": False, "detail": "Session expired"})
            raise AttendanceError("Session has expired.", receipt)
        receipt.append({"gate": "1. Session active", "passed": True, "detail": "Active"})

        # Gate 2: Student enrolled in subject
        enrolled = conn.execute(
            "SELECT 1 FROM enrollments WHERE student_profile_id = ? AND subject_id = ?",
            (student["profile_id"], sess["subject_id"]),
        ).fetchone()
        if enrolled is None:
            receipt.append({"gate": "2. Enrolled", "passed": False, "detail": "Not enrolled"})
            raise AttendanceError("You are not enrolled in this subject.", receipt)
        receipt.append({"gate": "2. Enrolled", "passed": True, "detail": "Enrolled"})

        # Gate 3: Not already marked
        existing = conn.execute(
            "SELECT 1 FROM attendance_records WHERE session_id = ? AND student_profile_id = ?",
            (session_id, student["profile_id"]),
        ).fetchone()
        if existing is not None:
            receipt.append({"gate": "3. Not duplicate", "passed": False, "detail": "Already marked"})
            raise AttendanceError("Attendance already marked for this session.", receipt)
        receipt.append({"gate": "3. Not duplicate", "passed": True, "detail": "First attempt"})

        # Gate 4: Device binding
        shared_device = _bind_device(conn, student["profile_id"], device_fingerprint)
        receipt.append(
            {
                "gate": "4. Device binding",
                "passed": True,
                "detail": "Shared device flagged" if shared_device else "Unique device",
            }
        )

        # Gate 5: Rotating room code (pyotp TOTP)
        totp = pyotp.TOTP(sess["totp_secret"], interval=30)
        if not totp.verify(room_code.strip(), valid_window=4):
            receipt.append({"gate": "5. Room code", "passed": False, "detail": "Invalid or expired code"})
            raise AttendanceError("Invalid or expired room code.", receipt)
        receipt.append({"gate": "5. Room code", "passed": True, "detail": "Valid TOTP"})

    # Gate 6: GPS present, accurate, inside geofence
    try:
        geo_res = check_geofence(
            gps_dict,
            sess["teacher_lat"],
            sess["teacher_lon"],
            sess["radius_meters"],
        )
    except GeoError as exc:
        receipt.append({"gate": "6. GPS geofence", "passed": False, "detail": str(exc)})
        raise AttendanceError(str(exc), receipt) from exc

    if not geo_res["inside"]:
        msg = f"Outside geofence ({geo_res['distance_meters']:.1f} m > {sess['radius_meters']:.0f} m)."
        receipt.append({"gate": "6. GPS geofence", "passed": False, "detail": msg})
        raise AttendanceError(msg, receipt)
    receipt.append(
        {
            "gate": "6. GPS geofence",
            "passed": True,
            "detail": f"Inside ({geo_res['distance_meters']:.1f} m)",
        }
    )

    mode = sess["mode"]
    face_result = "SKIPPED"
    voice_result = "SKIPPED"

    # Gate 7: Face check (if mode requires)
    if mode in ("face", "face+voice"):
        if not face_image_bytes:
            receipt.append({"gate": "7. Face check", "passed": False, "detail": "No face image provided"})
            raise AttendanceError("Face capture is required for this session.", receipt)
        try:
            f_res = verify_face(student, face_image_bytes, db_path=db_path)
        except FaceError as exc:
            receipt.append({"gate": "7. Face check", "passed": False, "detail": str(exc)})
            raise AttendanceError(str(exc), receipt) from exc
        if not f_res["matched"]:
            msg = (
                f"This photo does not match your registered face biometrics "
                f"(similarity {f_res['similarity']:.2f} < {f_res['threshold']:.2f})."
            )
            receipt.append({"gate": "7. Face check", "passed": False, "detail": msg})
            raise AttendanceError(msg, receipt)
        face_result = f"PASS ({f_res['similarity']:.2f})"
        receipt.append({"gate": "7. Face check", "passed": True, "detail": face_result})
    else:
        receipt.append({"gate": "7. Face check", "passed": True, "detail": "Not required"})

    # Gate 8: Voice + spoken-digit challenge (if mode requires)
    if mode in ("voice", "face+voice"):
        if voice_challenge_id is None or not voice_audio_bytes:
            receipt.append({"gate": "8. Voice challenge", "passed": False, "detail": "No voice audio provided"})
            raise AttendanceError("Voice recording for the 4-digit challenge is required.", receipt)
        try:
            v_res = verify_voice_challenge(
                student,
                voice_challenge_id,
                voice_audio_bytes,
                typed_code=voice_typed_code,
                db_path=db_path,
            )
        except VoiceError as exc:
            receipt.append({"gate": "8. Voice challenge", "passed": False, "detail": str(exc)})
            raise AttendanceError(str(exc), receipt) from exc
        if not v_res["matched"]:
            if not v_res["speaker_ok"]:
                msg = (
                    f"This voice does not match your registered voice biometrics "
                    f"(similarity {v_res['similarity']:.2f} < {v_res['threshold']:.2f})."
                )
            else:
                msg = (
                    f"Spoken digits did not match the challenge "
                    f"(heard '{v_res['transcribed_digits'] or 'nothing'}')."
                )
            receipt.append({"gate": "8. Voice challenge", "passed": False, "detail": msg})
            raise AttendanceError(msg, receipt)
        voice_result = f"PASS ({v_res['similarity']:.2f})"
        receipt.append({"gate": "8. Voice challenge", "passed": True, "detail": voice_result})
    else:
        receipt.append({"gate": "8. Voice challenge", "passed": True, "detail": "Not required"})

    # Explainable risk scoring & status
    risk = evaluate_risk(
        shared_device=shared_device,
        distance_meters=geo_res["distance_meters"],
        radius_meters=sess["radius_meters"],
        accuracy_meters=geo_res["accuracy_meters"],
    )
    risk_score = risk["score"]
    risk_level = risk["level"]
    risk_reasons_json = json.dumps(risk["reasons"])

    status = "REVIEW" if risk_level == "REVIEW" else "PRESENT"
    now = datetime.now().astimezone()
    marked_date = now.strftime("%Y-%m-%d")
    marked_time = now.strftime("%H:%M:%S")

    try:
        with get_connection(db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO attendance_records
                    (session_id, student_profile_id, teacher_profile_id, subject_id,
                     marked_date, marked_time, face_result, voice_result, location_result,
                     distance_meters, radius_meters, risk_score, risk_level, risk_reasons, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    student["profile_id"],
                    sess["teacher_profile_id"],
                    sess["subject_id"],
                    marked_date,
                    marked_time,
                    face_result,
                    voice_result,
                    f"INSIDE ({geo_res['distance_meters']:.1f}m)",
                    geo_res["distance_meters"],
                    sess["radius_meters"],
                    risk_score,
                    risk_level,
                    risk_reasons_json,
                    status,
                ),
            )
            record_id = cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise AttendanceError("Attendance already marked for this session.", receipt) from exc

    create_notification(
        student["profile_id"],
        f"Attendance {status}",
        f"Session #{session_id} recorded as {status} (risk: {risk_level}).",
        category="success" if status == "PRESENT" else "warning",
        db_path=db_path,
    )

    return {
        "record_id": record_id,
        "status": status,
        "risk_score": risk_score,
        "risk_level": risk_level,
        "risk_reasons": risk["reasons"],
        "receipt": receipt,
    }
