"""Tests for fixed 5-metre GPS geofence across session creation and attendance gates."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from app.attendance import AttendanceError, get_session_room_code, start_session, submit_attendance
from app.auth import register_student, register_teacher
from app.db import get_connection, init_db
from app.geo import GeoError, check_geofence
from app.subjects import create_subject, join_subject_by_code


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_5m_geo.db"
    init_db(db_file)
    return db_file


def test_5m_geofence_inside_outside_and_accuracy() -> None:
    t_lat, t_lon = 12.971600, 77.594600
    # ~2.2m away -> inside 5m
    inside = check_geofence({"latitude": 12.971620, "longitude": 77.594600, "accuracy": 5.0}, t_lat, t_lon, 5.0)
    assert inside["inside"] is True
    assert inside["distance_meters"] <= 5.0

    # ~11.1m away -> outside 5m
    outside = check_geofence({"latitude": 12.971700, "longitude": 77.594600, "accuracy": 5.0}, t_lat, t_lon, 5.0)
    assert outside["inside"] is False
    assert outside["distance_meters"] > 5.0

    # Poor accuracy rejected
    with pytest.raises(GeoError, match="accuracy too poor"):
        check_geofence({"latitude": t_lat, "longitude": t_lon, "accuracy": 150.0}, t_lat, t_lon, 5.0)


def test_session_uses_fixed_5m_and_failed_gps_creates_no_attendance(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof", "pass123", "T1", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu1", "pass123", "S1", db_path=temp_db)
    subj = create_subject(t1, "AI", "CS101", db_path=temp_db)
    join_subject_by_code(s1, subj["join_code"], db_path=temp_db)

    sess = start_session(t1, subj["id"], "face", 12.971600, 77.594600, db_path=temp_db)
    assert sess["radius_meters"] == 5.0

    # Custom radius within 0-10m allowed; out-of-range rejected
    sess_custom = start_session(t1, subj["id"], "face", 12.971600, 77.594600, radius_meters=8.5, db_path=temp_db)
    assert sess_custom["radius_meters"] == 8.5

    with pytest.raises(AttendanceError, match="between 0 and 10"):
        start_session(t1, subj["id"], "face", 12.971600, 77.594600, radius_meters=12.0, db_path=temp_db)

    with pytest.raises(AttendanceError, match="between 0 and 10"):
        start_session(t1, subj["id"], "face", 12.971600, 77.594600, radius_meters=0.0, db_path=temp_db)

    code = get_session_room_code(t1, sess["session_id"], db_path=temp_db)

    # Outside 5m -> refused, no attendance row created
    with pytest.raises(AttendanceError, match="Outside geofence"):
        submit_attendance(
            s1,
            session_id=sess["session_id"],
            room_code=code,
            device_fingerprint="d1",
            gps_dict={"latitude": 12.971700, "longitude": 77.594600, "accuracy": 5.0},
            face_image_bytes=b"img",
            db_path=temp_db,
        )

    with get_connection(temp_db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM attendance_records").fetchone()[0] == 0

    # Within 5m -> recorded
    with patch("app.attendance.verify_face", return_value={"matched": True, "similarity": 0.95, "threshold": 0.55}):
        res = submit_attendance(
            s1,
            session_id=sess["session_id"],
            room_code=code,
            device_fingerprint="d1",
            gps_dict={"latitude": 12.971610, "longitude": 77.594600, "accuracy": 5.0},
            face_image_bytes=b"img",
            db_path=temp_db,
        )
        assert res["status"] == "PRESENT"
