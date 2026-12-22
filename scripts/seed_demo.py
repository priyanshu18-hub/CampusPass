"""Seed demo accounts, subject, enrollments, and sample biometric profiles."""

from __future__ import annotations

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import soundfile as sf

from app.auth import AuthError, login_user, register_student, register_teacher
from app.config import settings
from app.db import get_connection, init_db
from app.subjects import SubjectError, create_subject, join_subject_by_code


def _seed_biometrics(student_profile_id: int) -> None:
    fernet = settings.get_fernet()
    face_emb = np.ones(128, dtype=np.float32)
    face_emb /= np.linalg.norm(face_emb)
    voice_emb = np.ones(256, dtype=np.float32)
    voice_emb /= np.linalg.norm(voice_emb)

    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO face_profiles (student_profile_id, encrypted_embedding, sample_count, consent_given)
            VALUES (?, ?, 1, 1)
            """,
            (student_profile_id, fernet.encrypt(face_emb.tobytes())),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO voice_profiles (student_profile_id, encrypted_embedding, sample_count, consent_given)
            VALUES (?, ?, 1, 1)
            """,
            (student_profile_id, fernet.encrypt(voice_emb.tobytes())),
        )


def main() -> None:
    init_db()
    try:
        t = register_teacher("prof@campuspass.edu", "Dr. Sharma", "demo1234", "TCH101", "CSE")
    except AuthError:
        t = login_user("prof@campuspass.edu", "demo1234")["user"]

    for email, name, sid in [
        ("alice@bmsit.in", "Alice Verma", "STU101"),
        ("bob@bmsit.in", "Bob Rao", "STU102"),
    ]:
        try:
            s = register_student(email, name, "demo1234", sid, "CSE", "7")
            with get_connection() as conn:
                conn.execute("UPDATE profiles SET email_verified = 1 WHERE id = ?", (s["profile_id"],))
        except AuthError:
            with get_connection() as conn:
                conn.execute("UPDATE profiles SET email_verified = 1 WHERE email = ?", (email,))
            s = login_user(email, "demo1234")["user"]
        _seed_biometrics(s["profile_id"])

    try:
        subj = create_subject(t, "Artificial Intelligence", "CS401")
    except SubjectError:
        with get_connection() as conn:
            row = conn.execute("SELECT * FROM subjects WHERE code = 'CS401'").fetchone()
            subj = dict(row)

    for email in ("alice@bmsit.in", "bob@bmsit.in"):
        s = login_user(email, "demo1234")["user"]
        try:
            join_subject_by_code(s, subj["join_code"])
        except SubjectError:
            pass

    print("Demo seeded:")
    print("  Teacher: prof@campuspass.edu / demo1234")
    print("  Student 1: alice@bmsit.in / demo1234")
    print("  Student 2: bob@bmsit.in / demo1234")
    print(f"  Subject: CS401 (join code: {subj['join_code']})")


if __name__ == "__main__":
    main()
