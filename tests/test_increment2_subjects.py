"""Increment 2 tests: subjects, QR join codes, expiry/revocation, and enrollment."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.auth import register_student, register_teacher
from app.db import get_connection, init_db
from app.subjects import (
    SubjectError,
    create_subject,
    decode_qr_from_image_bytes,
    generate_join_qr_png,
    join_subject_by_code,
    list_student_subjects,
    list_teacher_subjects,
    revoke_join_code,
)


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_subjects.db"
    init_db(db_file)
    return db_file


def test_subject_qr_and_enrollment_flow(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof One", "pass123", "T001", db_path=temp_db)
    t2 = register_teacher("t2@example.com", "Prof Two", "pass123", "T002", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)

    subj1 = create_subject(t1, "AI Systems", "CS401", db_path=temp_db)
    subj2 = create_subject(t2, "Databases", "CS301", db_path=temp_db)

    assert len(list_teacher_subjects(t1, db_path=temp_db)) == 1
    assert list_teacher_subjects(t1, db_path=temp_db)[0]["code"] == "CS401"
    assert len(list_teacher_subjects(t2, db_path=temp_db)) == 1

    qr_bytes = generate_join_qr_png(subj1["join_code"])
    decoded = decode_qr_from_image_bytes(qr_bytes)
    assert decoded == subj1["join_code"]

    joined = join_subject_by_code(s1, decoded, db_path=temp_db)
    assert joined["code"] == "CS401"
    assert len(list_student_subjects(s1, db_path=temp_db)) == 1

    # Duplicate enrollment rejected
    with pytest.raises(SubjectError, match="already enrolled"):
        join_subject_by_code(s1, decoded, db_path=temp_db)

    # Revoked code rejected
    revoke_join_code(t2, subj2["id"], revoked=True, db_path=temp_db)
    with pytest.raises(SubjectError, match="revoked"):
        join_subject_by_code(s1, subj2["join_code"], db_path=temp_db)


def test_expired_join_code_rejected(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof One", "pass123", "T001", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)
    subj = create_subject(t1, "Networks", "CS302", db_path=temp_db)

    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    with get_connection(temp_db) as conn:
        conn.execute(
            "UPDATE subjects SET join_code_expires_at = ? WHERE id = ?",
            (past, subj["id"]),
        )

    with pytest.raises(SubjectError, match="expired"):
        join_subject_by_code(s1, subj["join_code"], db_path=temp_db)
