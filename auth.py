"""Authentication, password hashing (Argon2), signed tokens, and role guards."""

from __future__ import annotations

import re
import secrets
import smtplib
import sqlite3
from email.message import EmailMessage
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import settings
from app.db import get_connection

_HASHER = PasswordHasher()
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(ValueError):
    """Raised on invalid registration, login, or token."""


class AuthorizationError(PermissionError):
    """Raised when a user lacks the required role."""


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.app_secret_key, salt="campuspass-session")


def get_user_by_profile_id(profile_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Load a user dict (including role-specific IDs) by profile_id."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, email, full_name, role FROM profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
        if row is None:
            return None
        user: dict[str, Any] = {
            "profile_id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "role": row["role"],
        }
        if row["role"] == "student":
            srow = conn.execute(
                "SELECT student_id, department, semester FROM students WHERE profile_id = ?",
                (row["id"],),
            ).fetchone()
            if srow:
                user["student_id"] = srow["student_id"]
                user["department"] = srow["department"]
                user["semester"] = srow["semester"]
        elif row["role"] == "teacher":
            trow = conn.execute(
                "SELECT teacher_id, department FROM teachers WHERE profile_id = ?",
                (row["id"],),
            ).fetchone()
            if trow:
                user["teacher_id"] = trow["teacher_id"]
                user["department"] = trow["department"]
        return user


def create_session_token(user: dict[str, Any]) -> str:
    """Create a signed session token for an authenticated user."""
    payload = {
        "profile_id": user["profile_id"],
        "email": user["email"],
        "role": user["role"],
        "full_name": user["full_name"],
    }
    return _serializer().dumps(payload)


def verify_session_token(token: str, max_age: int = 86400) -> dict[str, Any]:
    """Verify a signed session token and return its payload."""
    try:
        return _serializer().loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired) as exc:
        raise AuthError("Invalid or expired session token.") from exc


def require_role(user: dict[str, Any] | None, expected_role: str | Iterable[str]) -> dict[str, Any]:
    """Enforce role-based access control in backend functions."""
    if not user:
        raise AuthorizationError("Authentication required.")
    allowed = {expected_role} if isinstance(expected_role, str) else set(expected_role)
    if user.get("role") not in allowed:
        raise AuthorizationError(f"Access denied: {', '.join(sorted(allowed))} role required.")
    return user


def _validate_registration_inputs(
    email: str, full_name: str, password: str, code_id: str, code_label: str
) -> tuple[str, str, str]:
    email_clean = email.strip().lower()
    name_clean = full_name.strip()
    id_clean = code_id.strip().upper()
    if not _EMAIL_RE.match(email_clean):
        raise AuthError("Please enter a valid email address.")
    if len(name_clean) < 2:
        raise AuthError("Full name must be at least 2 characters.")
    if len(password) < 6:
        raise AuthError("Password must be at least 6 characters.")
    if len(id_clean) < 2:
        raise AuthError(f"{code_label} must be at least 2 characters.")
    return email_clean, name_clean, id_clean


def register_student(
    email: str,
    full_name: str,
    password: str,
    student_id: str,
    department: str = "",
    semester: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register a new student account (requires @bmsit.in email + OTP verification)."""
    email_clean, name_clean, sid_clean = _validate_registration_inputs(
        email, full_name, password, student_id, "Student ID"
    )
    if not email_clean.endswith("@bmsit.in"):
        raise AuthError("Students must register using an institutional @bmsit.in email address.")

    pw_hash = _HASHER.hash(password)
    otp_code = f"{secrets.randbelow(900000) + 100000}"
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=15)).isoformat()
    try:
        with get_connection(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO profiles (email, full_name, password_hash, role, email_verified) VALUES (?, ?, ?, 'student', 0)",
                (email_clean, name_clean, pw_hash),
            )
            profile_id = cur.lastrowid
            conn.execute(
                "INSERT INTO students (profile_id, student_id, department, semester) VALUES (?, ?, ?, ?)",
                (profile_id, sid_clean, department.strip(), semester.strip()),
            )
            conn.execute(
                "INSERT INTO email_verifications (email, otp_code, expires_at, used) VALUES (?, ?, ?, 0)",
                (email_clean, otp_code, expires_at),
            )
    except sqlite3.IntegrityError as exc:
        msg = str(exc).lower()
        if "email" in msg:
            raise AuthError("An account with this email already exists.") from exc
        if "student_id" in msg:
            raise AuthError("This Student ID is already registered.") from exc
        raise AuthError("Registration failed due to duplicate data.") from exc

    email_sent = _send_verification_email(email_clean, otp_code)

    return {
        "profile_id": profile_id,
        "email": email_clean,
        "full_name": name_clean,
        "role": "student",
        "student_id": sid_clean,
        "email_verified": False,
        "email_sent": email_sent,
        "verification_otp": otp_code,
    }


def _send_verification_email(to_email: str, otp_code: str) -> bool:
    """Send 6-digit verification OTP via SMTP if configured; return True if sent."""
    if not (settings.smtp_host and settings.smtp_user and settings.smtp_password):
        return False
    msg = EmailMessage()
    msg["Subject"] = "CampusPass — Verify your @bmsit.in email"
    msg["From"] = settings.smtp_from or settings.smtp_user
    msg["To"] = to_email
    msg.set_content(
        f"Your CampusPass email verification OTP is: {otp_code}\n\n"
        "This code expires in 15 minutes."
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
            server.starttls()
            server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return True
    except Exception:
        return False


def verify_student_email(
    email: str, otp_code: str, db_path: Path | None = None
) -> None:
    """Verify a student's @bmsit.in email using the 6-digit OTP."""
    email_clean = email.strip().lower()
    otp_clean = otp_code.strip()
    if not email_clean or not otp_clean:
        raise AuthError("Email and verification OTP are required.")

    now = datetime.now(timezone.utc)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, otp_code, expires_at, used
            FROM email_verifications
            WHERE email = ?
            ORDER BY id DESC LIMIT 1
            """,
            (email_clean,),
        ).fetchone()
        if row is None or row["used"] == 1 or row["otp_code"] != otp_clean:
            raise AuthError("Invalid or already used verification OTP.")
        if datetime.fromisoformat(row["expires_at"]) < now:
            raise AuthError("Verification OTP has expired.")

        conn.execute("UPDATE email_verifications SET used = 1 WHERE id = ?", (row["id"],))
        conn.execute("UPDATE profiles SET email_verified = 1 WHERE email = ?", (email_clean,))


def register_teacher(
    email: str,
    full_name: str,
    password: str,
    teacher_id: str,
    department: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register a new teacher account."""
    email_clean, name_clean, tid_clean = _validate_registration_inputs(
        email, full_name, password, teacher_id, "Teacher ID"
    )
    pw_hash = _HASHER.hash(password)
    try:
        with get_connection(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO profiles (email, full_name, password_hash, role) VALUES (?, ?, ?, 'teacher')",
                (email_clean, name_clean, pw_hash),
            )
            profile_id = cur.lastrowid
            conn.execute(
                "INSERT INTO teachers (profile_id, teacher_id, department) VALUES (?, ?, ?)",
                (profile_id, tid_clean, department.strip()),
            )
    except sqlite3.IntegrityError as exc:
        msg = str(exc).lower()
        if "email" in msg:
            raise AuthError("An account with this email already exists.") from exc
        if "teacher_id" in msg:
            raise AuthError("This Teacher ID is already registered.") from exc
        raise AuthError("Registration failed due to duplicate data.") from exc

    return {
        "profile_id": profile_id,
        "email": email_clean,
        "full_name": name_clean,
        "role": "teacher",
        "teacher_id": tid_clean,
    }


def register_admin(
    email: str,
    full_name: str,
    password: str,
    role: str = "dept_admin",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Register a department admin or system admin account."""
    if role not in ("dept_admin", "sys_admin"):
        raise AuthError("Admin role must be dept_admin or sys_admin.")
    email_clean, name_clean, _ = _validate_registration_inputs(
        email, full_name, password, "ADMIN", "Admin"
    )
    pw_hash = _HASHER.hash(password)
    try:
        with get_connection(db_path) as conn:
            cur = conn.execute(
                "INSERT INTO profiles (email, full_name, password_hash, role) VALUES (?, ?, ?, ?)",
                (email_clean, name_clean, pw_hash, role),
            )
            profile_id = cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise AuthError("An account with this email already exists.") from exc
    return {"profile_id": profile_id, "email": email_clean, "full_name": name_clean, "role": role}


def reset_password(email: str, new_password: str, db_path: Path | None = None) -> None:
    """Reset a user's password and clear any login lockout."""
    email_clean = email.strip().lower()
    if len(new_password) < 6:
        raise AuthError("New password must be at least 6 characters.")
    pw_hash = _HASHER.hash(new_password)
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE profiles SET password_hash = ? WHERE email = ?",
            (pw_hash, email_clean),
        )
        if cur.rowcount == 0:
            raise AuthError("No account found with this email.")
        conn.execute("DELETE FROM login_attempts WHERE email = ?", (email_clean,))

        if row["role"] == "student" and row["email_verified"] == 0:
            raise AuthError("Please verify your @bmsit.in email before signing in.")


def login_user(
    email: str, password: str, db_path: Path | None = None
) -> dict[str, Any]:
    """Authenticate a user by email and password with rate-limiting & lockout."""
    email_clean = email.strip().lower()
    if not email_clean or not password:
        raise AuthError("Email and password are required.")

    now = datetime.now(timezone.utc)
    with get_connection(db_path) as conn:
        attempt = conn.execute(
            "SELECT failed_count, locked_until FROM login_attempts WHERE email = ?",
            (email_clean,),
        ).fetchone()
        if attempt and attempt["locked_until"]:
            locked_until = datetime.fromisoformat(attempt["locked_until"])
            if locked_until > now:
                raise AuthError("Account temporarily locked due to repeated failed logins. Try again later.")

        row = conn.execute(
            "SELECT id, email, full_name, password_hash, role, email_verified FROM profiles WHERE email = ?",
            (email_clean,),
        ).fetchone()
        if row is None:
            raise AuthError("Invalid email or password.")

        try:
            _HASHER.verify(row["password_hash"], password)
        except VerifyMismatchError:
            fails = (attempt["failed_count"] if attempt else 0) + 1
            locked_str = (now + timedelta(minutes=5)).isoformat() if fails >= 5 else None
            conn.execute(
                """
                INSERT INTO login_attempts (email, failed_count, locked_until, last_attempt_at)
                VALUES (?, ?, ?, datetime('now'))
                ON CONFLICT(email) DO UPDATE SET
                    failed_count = excluded.failed_count,
                    locked_until = excluded.locked_until,
                    last_attempt_at = datetime('now')
                """,
                (email_clean, fails, locked_str),
            )
            conn.commit()
            raise AuthError("Invalid email or password.")

        conn.execute("DELETE FROM login_attempts WHERE email = ?", (email_clean,))

        if row["role"] == "student" and row["email_verified"] == 0:
            raise AuthError("Please verify your @bmsit.in email before signing in.")

        user: dict[str, Any] = {
            "profile_id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "role": row["role"],
        }
        if row["role"] == "student":
            srow = conn.execute(
                "SELECT student_id, department, semester FROM students WHERE profile_id = ?",
                (row["id"],),
            ).fetchone()
            if srow:
                user["student_id"] = srow["student_id"]
                user["department"] = srow["department"]
                user["semester"] = srow["semester"]
        elif row["role"] == "teacher":
            trow = conn.execute(
                "SELECT teacher_id, department FROM teachers WHERE profile_id = ?",
                (row["id"],),
            ).fetchone()
            if trow:
                user["teacher_id"] = trow["teacher_id"]
                user["department"] = trow["department"]

    token = create_session_token(user)
    return {"user": user, "token": token}
