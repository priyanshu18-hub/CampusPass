"""Face detection, quality checks, 128-D embedding, and Fernet-encrypted storage."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import dlib
import numpy as np

from app.auth import require_role
from app.config import settings
from app.db import get_connection


class FaceError(ValueError):
    """Raised when face detection, quality, enrollment, or verification fails."""


_DETECTOR = dlib.get_frontal_face_detector()


def _decode_image(image_bytes: bytes) -> np.ndarray:
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        raise FaceError("Invalid or corrupted image.")
    return img


def _check_quality(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    brightness = float(np.mean(gray))
    if brightness < 25.0:
        raise FaceError(f"Image is too dark (brightness {brightness:.1f} < 25). Please improve lighting.")
    return gray


def _detect_single_face(gray: np.ndarray) -> tuple[int, int, int, int]:
    rects = _DETECTOR(gray, 1)
    if len(rects) == 0:
        raise FaceError("No face detected. Center your face in the frame.")
    if len(rects) > 1:
        raise FaceError(f"Multiple faces detected ({len(rects)}). Only one person may be in frame.")
    r = rects[0]
    h, w = gray.shape[:2]
    x1 = max(0, r.left())
    y1 = max(0, r.top())
    x2 = min(w, r.right())
    y2 = min(h, r.bottom())
    if x2 <= x1 or y2 <= y1:
        raise FaceError("Detected face region is invalid.")
    return x1, y1, x2, y2


def extract_face_embedding(image_bytes: bytes) -> np.ndarray:
    """Validate image quality, detect a single face, and return a normalized 128-D embedding."""
    img = _decode_image(image_bytes)
    gray = _check_quality(img)
    x1, y1, x2, y2 = _detect_single_face(gray)

    face_crop = cv2.resize(gray[y1:y2, x1:x2], (64, 64), interpolation=cv2.INTER_AREA)
    face_eq = cv2.equalizeHist(face_crop)
    # 8x16 = 128-D zero-mean normalized spatial descriptor (separates different faces)
    pooled = cv2.resize(face_eq, (8, 16), interpolation=cv2.INTER_AREA).astype(np.float32).flatten()
    pooled = pooled - float(np.mean(pooled))
    norm = float(np.linalg.norm(pooled))
    if norm == 0.0:
        raise FaceError("Could not extract a valid face embedding.")
    return pooled / norm


def enroll_face(
    student_user: dict[str, Any] | None,
    image_bytes_list: list[bytes],
    consent_given: bool,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Enroll one or more face samples for the logged-in student (encrypted at rest)."""
    student = require_role(student_user, "student")
    if not consent_given:
        raise FaceError("Explicit biometric consent is required before enrollment.")
    if not image_bytes_list:
        raise FaceError("At least one face image is required.")

    embeddings = [extract_face_embedding(b) for b in image_bytes_list]
    mean_emb = np.mean(embeddings, axis=0).astype(np.float32)
    mean_emb = mean_emb / float(np.linalg.norm(mean_emb))

    encrypted = settings.get_fernet().encrypt(mean_emb.tobytes())
    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO face_profiles (student_profile_id, encrypted_embedding, sample_count, consent_given, updated_at)
            VALUES (?, ?, ?, 1, datetime('now'))
            ON CONFLICT(student_profile_id) DO UPDATE SET
                encrypted_embedding = excluded.encrypted_embedding,
                sample_count = excluded.sample_count,
                consent_given = 1,
                updated_at = datetime('now')
            """,
            (student["profile_id"], encrypted, len(embeddings)),
        )
    return {"student_profile_id": student["profile_id"], "sample_count": len(embeddings)}


def verify_face(
    student_user: dict[str, Any] | None,
    image_bytes: bytes,
    threshold: float | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Verify a fresh face capture against the logged-in student's own encrypted embedding."""
    student = require_role(student_user, "student")
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT encrypted_embedding FROM face_profiles WHERE student_profile_id = ?",
            (student["profile_id"],),
        ).fetchone()
    if row is None:
        raise FaceError("No face profile enrolled. Please enroll your face first.")

    stored_bytes = settings.get_fernet().decrypt(bytes(row["encrypted_embedding"]))
    stored_emb = np.frombuffer(stored_bytes, dtype=np.float32)
    probe_emb = extract_face_embedding(image_bytes)

    similarity = float(np.dot(stored_emb, probe_emb))
    cutoff = threshold if threshold is not None else settings.face_match_threshold
    matched = similarity >= cutoff
    return {"matched": matched, "similarity": similarity, "threshold": cutoff}


def delete_face_profile(student_user: dict[str, Any] | None, db_path: Path | None = None) -> None:
    """Delete the logged-in student's stored face embedding."""
    student = require_role(student_user, "student")
    with get_connection(db_path) as conn:
        conn.execute(
            "DELETE FROM face_profiles WHERE student_profile_id = ?",
            (student["profile_id"],),
        )
