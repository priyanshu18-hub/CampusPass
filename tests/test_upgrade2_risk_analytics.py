"""Upgrade 2 tests: explainable risk engine, attendance corrections, and shortage calculator."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from app.analytics import calculate_shortage_prediction
from app.attendance import get_session_room_code, start_session, submit_attendance
from app.audit import AuditError, correct_attendance_record, verify_audit_chain
from app.auth import register_student, register_teacher
from app.db import get_connection, init_db
from app.risk import evaluate_risk
from app.subjects import create_subject, join_subject_by_code


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_upgrade2.db"
    init_db(db_file)
    return db_file


def test_explainable_risk_and_shortage_calculator() -> None:
    r = evaluate_risk(shared_device=True, distance_meters=90.0, radius_meters=100.0)
    assert r["score"] == 70
    assert r["level"] == "REVIEW"
    assert len(r["reasons"]) == 2

    short = calculate_shortage_prediction(conducted=10, attended=6, target_pct=75.0)
    assert short["status"] == "SHORTAGE"
    assert short["classes_to_attend"] == 6  # (6+6)/(10+6) = 12/16 = 75%

    safe = calculate_shortage_prediction(conducted=10, attended=9, target_pct=75.0)
    assert safe["status"] == "SAFE"
    assert safe["classes_can_miss"] == 2  # 9/(10+2) = 9/12 = 75%


def test_attendance_correction_preserves_history(temp_db: Path) -> None:
    t1 = register_teacher("t1@example.com", "Prof", "pass123", "T1", db_path=temp_db)
    s1 = register_student("s1@example.com", "Stu1", "pass123", "S1", db_path=temp_db)
    subj = create_subject(t1, "AI", "CS101", db_path=temp_db)
    join_subject_by_code(s1, subj["join_code"], db_path=temp_db)
    sess = start_session(t1, subj["id"], "face", 12.9716, 77.5946, 5.0, db_path=temp_db)
    code = get_session_room_code(t1, sess["session_id"], db_path=temp_db)

    with patch("app.attendance.verify_face", return_value={"matched": True, "similarity": 0.95, "threshold": 0.55}):
        rec = submit_attendance(
            s1,
            session_id=sess["session_id"],
            room_code=code,
            device_fingerprint="d1",
            gps_dict={"latitude": 12.9716, "longitude": 77.5946, "accuracy": 10.0},
            face_image_bytes=b"img",
            db_path=temp_db,
        )

    with pytest.raises(AuditError, match="mandatory correction reason"):
        correct_attendance_record(t1, rec["record_id"], "REJECTED", " ", db_path=temp_db)

    corr = correct_attendance_record(t1, rec["record_id"], "REJECTED", "Left classroom early", db_path=temp_db)
    assert corr["old_status"] == "PRESENT"
    assert corr["new_status"] == "REJECTED"

    with get_connection(temp_db) as conn:
        rows = conn.execute("SELECT * FROM attendance_corrections WHERE attendance_record_id = ?", (rec["record_id"],)).fetchall()
        assert len(rows) == 1
    ok, _ = verify_audit_chain(db_path=temp_db)
    assert ok is True
