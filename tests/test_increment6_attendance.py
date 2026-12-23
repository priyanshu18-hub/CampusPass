"""Increment 6 tests: 8-gate anti-proxy attendance engine."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from app.attendance import (
    AttendanceError,
    end_session,
    get_session_room_code,
    start_session,
    submit_attendance,
)
from app.auth import AuthorizationError, register_student, register_teacher
from app.db import get_connection, init_db
from app.subjects import create_subject, join_subject_by_code


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_attendance.db"
    init_db(db_file)
    return db_file


def test_gates_fail_and_pass_correctly(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof", "pass123", "T1", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu1", "pass123", "S1", db_path=temp_db)
    s2 = register_student("s2@example.com", "Stu2", "pass123", "S2", db_path=temp_db)
    subj = create_subject(t1, "AI", "CS101", db_path=temp_db)
    join_subject_by_code(s1, subj["join_code"], db_path=temp_db)

    # Student cannot start a session
    with pytest.raises(AuthorizationError):
        start_session(s1, subj["id"], "face", 12.9716, 77.5946, db_path=temp_db)

    sess = start_session(t1, subj["id"], "face", 12.9716, 77.5946, 5.0, db_path=temp_db)
    code = get_session_room_code(t1, sess["session_id"], db_path=temp_db)
    gps_ok = {"latitude": 12.9716, "longitude": 77.5946, "accuracy": 10.0}

    # Gate 2: Not enrolled
    with pytest.raises(AttendanceError, match="not enrolled"):
        submit_attendance(s2, session_id=sess["session_id"], room_code=code, device_fingerprint="dev2", gps_dict=gps_ok, db_path=temp_db)

    # Gate 5: Wrong room code
    with pytest.raises(AttendanceError, match="Invalid or expired room code"):
        submit_attendance(s1, session_id=sess["session_id"], room_code="000000", device_fingerprint="dev1", gps_dict=gps_ok, db_path=temp_db)

    # Gate 6: Outside geofence
    with pytest.raises(AttendanceError, match="Outside geofence"):
        submit_attendance(
            s1,
            session_id=sess["session_id"],
            room_code=code,
            device_fingerprint="dev1",
            gps_dict={"latitude": 12.9800, "longitude": 77.5946, "accuracy": 10.0},
            db_path=temp_db,
        )

    # All gates pass (face-only mode does not require voice)
    with patch("app.attendance.verify_face", return_value={"matched": True, "similarity": 0.95, "threshold": 0.55}):
        res = submit_attendance(
            s1,
            session_id=sess["session_id"],
            room_code=code,
            device_fingerprint="dev1",
            gps_dict=gps_ok,
            face_image_bytes=b"fake-img",
            db_path=temp_db,
        )
        assert res["status"] == "PRESENT"
        assert len(res["receipt"]) == 8

    # Gate 3: Duplicate attempt rejected
    with pytest.raises(AttendanceError, match="already marked"):
        submit_attendance(
            s1,
            session_id=sess["session_id"],
            room_code=code,
            device_fingerprint="dev1",
            gps_dict=gps_ok,
            face_image_bytes=b"fake-img",
            db_path=temp_db,
        )

    # Gate 1: Ended session rejected
    end_session(t1, sess["session_id"], db_path=temp_db)
    join_subject_by_code(s2, subj["join_code"], db_path=temp_db)
    with pytest.raises(AttendanceError, match="not active"):
        submit_attendance(
            s2,
            session_id=sess["session_id"],
            room_code=code,
            device_fingerprint="dev2",
            gps_dict=gps_ok,
            face_image_bytes=b"fake-img",
            db_path=temp_db,
        )

    with get_connection(temp_db) as conn:
        count = conn.execute("SELECT COUNT(*) FROM attendance_records").fetchone()[0]
        assert count == 1
