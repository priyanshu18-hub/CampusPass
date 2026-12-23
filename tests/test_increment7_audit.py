"""Increment 7 tests: shared-device REVIEW, mandatory reason, and hash-chain tamper detection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from app.attendance import get_session_room_code, start_session, submit_attendance
from app.audit import AuditError, append_audit, review_attendance_record, verify_audit_chain
from app.auth import register_student, register_teacher
from app.db import get_connection, init_db
from app.subjects import create_subject, join_subject_by_code


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_audit.db"
    init_db(db_file)
    return db_file


def test_shared_device_goes_to_review_and_tamper_detected(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof", "pass123", "T1", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu1", "pass123", "S1", db_path=temp_db)
    s2 = register_student("s2@example.com", "Stu2", "pass123", "S2", db_path=temp_db)
    subj = create_subject(t1, "AI", "CS101", db_path=temp_db)
    join_subject_by_code(s1, subj["join_code"], db_path=temp_db)
    join_subject_by_code(s2, subj["join_code"], db_path=temp_db)

    sess = start_session(t1, subj["id"], "face", 12.9716, 77.5946, 5.0, db_path=temp_db)
    code = get_session_room_code(t1, sess["session_id"], db_path=temp_db)
    gps_ok = {"latitude": 12.9716, "longitude": 77.5946, "accuracy": 10.0}

    with patch("app.attendance.verify_face", return_value={"matched": True, "similarity": 0.95, "threshold": 0.55}):
        r1 = submit_attendance(s1, session_id=sess["session_id"], room_code=code, device_fingerprint="shared-phone", gps_dict=gps_ok, face_image_bytes=b"img", db_path=temp_db)
        assert r1["status"] == "PRESENT"

        r2 = submit_attendance(s2, session_id=sess["session_id"], room_code=code, device_fingerprint="shared-phone", gps_dict=gps_ok, face_image_bytes=b"img", db_path=temp_db)
        assert r2["status"] == "REVIEW"

    # Reason is mandatory
    with pytest.raises(AuditError, match="mandatory reason"):
        review_attendance_record(t1, r2["record_id"], "APPROVED", "  ", db_path=temp_db)

    res = review_attendance_record(t1, r2["record_id"], "APPROVED", "Verified in person", db_path=temp_db)
    assert res["status"] == "PRESENT"

    append_audit(t1["profile_id"], "SESSION_END", f"session_id={sess['session_id']}", db_path=temp_db)
    ok, _ = verify_audit_chain(db_path=temp_db)
    assert ok is True

    # Tamper with an audit row -> verify_audit_chain must detect it
    with get_connection(temp_db) as conn:
        conn.execute("UPDATE audit_log SET details = 'tampered' WHERE id = 1")
    ok_after, msg = verify_audit_chain(db_path=temp_db)
    assert ok_after is False
    assert "Tampered" in msg
