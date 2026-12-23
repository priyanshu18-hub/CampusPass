"""Increment 5 tests: Haversine, geofence, accuracy/permission handling, and session-end stop."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.auth import register_student, register_teacher
from app.db import get_connection, init_db
from app.geo import (
    GeoError,
    build_geofence_map,
    check_geofence,
    haversine_distance_meters,
    record_location_update,
)
from app.subjects import create_subject


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_geo.db"
    init_db(db_file)
    return db_file


def test_haversine_known_coordinates() -> None:
    # ~111.19 km per degree of latitude
    d = haversine_distance_meters(12.9716, 77.5946, 12.9725, 77.5946)
    assert 95.0 <= d <= 105.0
    assert haversine_distance_meters(12.9716, 77.5946, 12.9716, 77.5946) == pytest.approx(0.0, abs=1e-6)


def test_geofence_inside_outside_edge_and_errors() -> None:
    t_lat, t_lon = 12.9716, 77.5946
    inside = check_geofence(
        {"latitude": 12.9717, "longitude": 77.5946, "accuracy": 15.0},
        t_lat,
        t_lon,
        100.0,
    )
    assert inside["inside"] is True

    outside = check_geofence(
        {"latitude": 12.9735, "longitude": 77.5946, "accuracy": 15.0},
        t_lat,
        t_lon,
        100.0,
    )
    assert outside["inside"] is False

    with pytest.raises(GeoError, match="missing"):
        check_geofence(None, t_lat, t_lon, 100.0)

    with pytest.raises(GeoError, match="PERMISSION_DENIED"):
        check_geofence(
            {"error": "User denied", "error_code": "PERMISSION_DENIED"},
            t_lat,
            t_lon,
            100.0,
        )

    with pytest.raises(GeoError, match="accuracy too poor"):
        check_geofence(
            {"latitude": t_lat, "longitude": t_lon, "accuracy": 250.0},
            t_lat,
            t_lon,
            100.0,
            max_accuracy_meters=100.0,
        )


def test_location_updates_stop_when_session_ends_and_map_builds(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof", "pass123", "T1", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu", "pass123", "S1", db_path=temp_db)
    subj = create_subject(t1, "AI", "CS101", db_path=temp_db)

    exp = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
    with get_connection(temp_db) as conn:
        cur = conn.execute(
            """
            INSERT INTO attendance_sessions
                (subject_id, teacher_profile_id, mode, totp_secret, teacher_lat, teacher_lon, radius_meters, status, expires_at)
            VALUES (?, ?, 'face', 'JBSWY3DPEHPK3PXP', 12.9716, 77.5946, 100.0, 'active', ?)
            """,
            (subj["id"], t1["profile_id"], exp),
        )
        sess_id = cur.lastrowid

    res = record_location_update(
        s1, sess_id, {"latitude": 12.9716, "longitude": 77.5946, "accuracy": 10.0}, db_path=temp_db
    )
    assert res["inside"] is True

    # End session -> location update must be refused
    with get_connection(temp_db) as conn:
        conn.execute("UPDATE attendance_sessions SET status = 'ended' WHERE id = ?", (sess_id,))

    with pytest.raises(GeoError, match="Session has ended"):
        record_location_update(
            s1, sess_id, {"latitude": 12.9716, "longitude": 77.5946, "accuracy": 10.0}, db_path=temp_db
        )

    m = build_geofence_map(12.9716, 77.5946, 100.0, [{"latitude": 12.9716, "longitude": 77.5946, "inside_geofence": 1, "distance_meters": 0.0}])
    assert m is not None
