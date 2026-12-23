"""Increment 8 tests: dashboard percentage maths, DB counts, cross-user isolation, and Excel export."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pytest

from app.analytics import (
    export_attendance_excel,
    get_student_dashboard_data,
    get_teacher_dashboard_data,
)
from app.attendance import get_session_room_code, start_session, submit_attendance
from app.auth import AuthorizationError, register_student, register_teacher
from app.db import init_db
from app.subjects import create_subject, join_subject_by_code


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_dashboards.db"
    init_db(db_file)
    return db_file


def test_percentages_counts_isolation_and_excel_export(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof", "pass123", "T1", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu1", "pass123", "S1", db_path=temp_db)
    s2 = register_student("s2@example.com", "Stu2", "pass123", "S2", db_path=temp_db)

    subj = create_subject(t1, "AI", "CS101", db_path=temp_db)
    join_subject_by_code(s1, subj["join_code"], db_path=temp_db)
    join_subject_by_code(s2, subj["join_code"], db_path=temp_db)

    gps_ok = {"latitude": 12.9716, "longitude": 77.5946, "accuracy": 10.0}
    with patch("app.attendance.verify_face", return_value={"matched": True, "similarity": 0.95, "threshold": 0.55}):
        # Session 1: s1 attends
        ses1 = start_session(t1, subj["id"], "face", 12.9716, 77.5946, 5.0, db_path=temp_db)
        c1 = get_session_room_code(t1, ses1["session_id"], db_path=temp_db)
        submit_attendance(s1, session_id=ses1["session_id"], room_code=c1, device_fingerprint="d1", gps_dict=gps_ok, face_image_bytes=b"i", db_path=temp_db)

        # Session 2: s1 does not attend
        start_session(t1, subj["id"], "face", 12.9716, 77.5946, 5.0, db_path=temp_db)

    s1_data = get_student_dashboard_data(s1, db_path=temp_db)
    assert s1_data["per_subject"][0]["conducted"] == 2
    assert s1_data["per_subject"][0]["attended"] == 1
    assert s1_data["per_subject"][0]["percentage"] == 50.0

    # Cross-user access blocked
    with pytest.raises(AuthorizationError):
        get_teacher_dashboard_data(s1, db_path=temp_db)
    with pytest.raises(AuthorizationError):
        get_student_dashboard_data(t1, db_path=temp_db)

    t_data = get_teacher_dashboard_data(t1, db_path=temp_db)
    assert t_data["counts"]["present"] == 1
    assert t_data["counts"]["face_ok"] == 1

    xlsx_bytes = export_attendance_excel(t1, db_path=temp_db)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb["Attendance"]
    assert ws.max_row == 2  # header + 1 record
