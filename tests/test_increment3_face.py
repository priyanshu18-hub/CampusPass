"""Increment 3 tests: face quality, detection, encrypted storage, and verification."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import cv2
import dlib
import numpy as np
import pytest

from app.auth import register_student
from app.db import get_connection, init_db
from app.face import FaceError, delete_face_profile, enroll_face, verify_face


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_face.db"
    init_db(db_file)
    return db_file


def _encode_png(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def _make_textured_image(seed: int, brightness: int = 140) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = rng.integers(
        max(0, brightness - 40), min(255, brightness + 40), size=(240, 240, 3), dtype=np.uint8
    )
    # Add sharp high-frequency edges so Laplacian sharpness > 40
    cv2.rectangle(img, (60, 60), (180, 180), (255, 255, 255), 3)
    cv2.circle(img, (100, 110), 10, (10, 10, 10), -1)
    cv2.circle(img, (140, 110), 10, (10, 10, 10), -1)
    return img


def test_dark_rejected_and_blurry_accepted(temp_db: Path) -> None:
    s1 = register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)

    dark = np.zeros((240, 240, 3), dtype=np.uint8)
    with pytest.raises(FaceError, match="too dark"):
        enroll_face(s1, [_encode_png(dark)], consent_given=True, db_path=temp_db)

    blurry = cv2.GaussianBlur(_make_textured_image(7), (21, 21), 5.0)
    one_rect = [dlib.rectangle(60, 60, 180, 180)]
    with patch("app.face._DETECTOR", return_value=one_rect):
        res = enroll_face(s1, [_encode_png(blurry)], consent_given=True, db_path=temp_db)
        assert res["sample_count"] == 1


def test_no_face_and_multiple_faces_rejected(temp_db: Path) -> None:
    s1 = register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)
    img = _encode_png(_make_textured_image(1))

    with patch("app.face._DETECTOR", return_value=[]):
        with pytest.raises(FaceError, match="No face detected"):
            enroll_face(s1, [img], consent_given=True, db_path=temp_db)

    two_rects = [dlib.rectangle(10, 10, 80, 80), dlib.rectangle(100, 10, 170, 80)]
    with patch("app.face._DETECTOR", return_value=two_rects):
        with pytest.raises(FaceError, match="Multiple faces"):
            enroll_face(s1, [img], consent_given=True, db_path=temp_db)


def test_enroll_verify_encrypted_and_delete(temp_db: Path) -> None:
    s1 = register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)
    face_a = _encode_png(_make_textured_image(42))
    face_b = _encode_png(_make_textured_image(99))
    one_rect = [dlib.rectangle(60, 60, 180, 180)]

    with patch("app.face._DETECTOR", return_value=one_rect):
        res = enroll_face(s1, [face_a], consent_given=True, db_path=temp_db)
        assert res["sample_count"] == 1

        # Same person accepted
        v_same = verify_face(s1, face_a, threshold=0.95, db_path=temp_db)
        assert v_same["matched"] is True

        # Different person rejected
        v_diff = verify_face(s1, face_b, threshold=0.999, db_path=temp_db)
        assert v_diff["matched"] is False

    # Verify DB stores encrypted bytes (not raw image)
    with get_connection(temp_db) as conn:
        row = conn.execute(
            "SELECT encrypted_embedding FROM face_profiles WHERE student_profile_id = ?",
            (s1["profile_id"],),
        ).fetchone()
        assert row is not None
        assert bytes(row["encrypted_embedding"]) != face_a

    delete_face_profile(s1, db_path=temp_db)
    with pytest.raises(FaceError, match="No face profile enrolled"):
        verify_face(s1, face_a, db_path=temp_db)
