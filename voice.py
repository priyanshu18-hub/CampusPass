"""Voice speaker embedding (Resemblyzer) + random 4-digit spoken challenge (Faster-Whisper)."""

from __future__ import annotations

import io
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from resemblyzer import VoiceEncoder, preprocess_wav

from app.auth import require_role
from app.config import settings
from app.db import get_connection


class VoiceError(ValueError):
    """Raised when voice audio, enrollment, challenge, or verification fails."""


_ENCODER: VoiceEncoder | None = None
_WHISPER_MODEL: Any = None

_WORD_TO_DIGIT = {
    "zero": "0",
    "oh": "0",
    "o": "0",
    "one": "1",
    "won": "1",
    "two": "2",
    "to": "2",
    "too": "2",
    "three": "3",
    "tree": "3",
    "four": "4",
    "for": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "ate": "8",
    "nine": "9",
    "niner": "9",
}


def _get_encoder() -> VoiceEncoder:
    global _ENCODER
    if _ENCODER is None:
        _ENCODER = VoiceEncoder()
    return _ENCODER


def _get_whisper():
    global _WHISPER_MODEL
    if _WHISPER_MODEL is None:
        from faster_whisper import WhisperModel

        whisper_dir = settings.model_cache_dir / "whisper"
        _WHISPER_MODEL = WhisperModel(
            "base.en",
            device="cpu",
            compute_type="int8",
            download_root=str(whisper_dir),
            local_files_only=True,
        )
    return _WHISPER_MODEL


def _decode_audio(audio_bytes: bytes) -> tuple[np.ndarray, int]:
    if not audio_bytes:
        raise VoiceError("Empty audio input.")
    try:
        data, sr = sf.read(io.BytesIO(audio_bytes), dtype="float32")
    except Exception as exc:
        raise VoiceError(f"Invalid audio format: {exc}") from exc

    if data.ndim > 1:
        data = np.mean(data, axis=1)
    duration = len(data) / float(sr)
    if duration < 0.5:
        raise VoiceError(f"Audio too short ({duration:.2f}s < 0.5s). Speak clearly for at least 1 second.")
    rms = float(np.sqrt(np.mean(np.square(data))))
    if rms < 0.005:
        raise VoiceError("Audio is too quiet or silent. Please speak closer to the microphone.")
    return data, int(sr)


def extract_voice_embedding(audio_bytes: bytes) -> np.ndarray:
    """Preprocess audio and return a 256-D L2-normalized Resemblyzer speaker embedding."""
    wav, sr = _decode_audio(audio_bytes)
    processed = preprocess_wav(wav, source_sr=sr)
    if len(processed) < 1600:
        raise VoiceError("Not enough speech detected in audio.")
    emb = _get_encoder().embed_utterance(processed).astype(np.float32)
    norm = float(np.linalg.norm(emb))
    if norm == 0.0:
        raise VoiceError("Failed to compute speaker embedding.")
    return emb / norm


def enroll_voice(
    student_user: dict[str, Any] | None,
    audio_bytes_list: list[bytes],
    consent_given: bool,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Enroll one or more voice samples for the logged-in student (encrypted at rest)."""
    student = require_role(student_user, "student")
    if not consent_given:
        raise VoiceError("Explicit biometric consent is required before voice enrollment.")
    if not audio_bytes_list:
        raise VoiceError("At least one voice recording is required.")

    embeddings = [extract_voice_embedding(b) for b in audio_bytes_list]
    mean_emb = np.mean(embeddings, axis=0).astype(np.float32)
    mean_emb = mean_emb / float(np.linalg.norm(mean_emb))
    encrypted = settings.get_fernet().encrypt(mean_emb.tobytes())

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO voice_profiles (student_profile_id, encrypted_embedding, sample_count, consent_given, updated_at)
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


def issue_voice_challenge(
    student_user: dict[str, Any] | None,
    session_id: int | None = None,
    ttl_seconds: int = 120,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Issue a single-use random 4-digit challenge code expiring in ttl_seconds."""
    student = require_role(student_user, "student")
    code = f"{secrets.randbelow(9000) + 1000}"
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).isoformat()

    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO voice_challenges (student_profile_id, session_id, challenge_code, expires_at, used)
            VALUES (?, ?, ?, ?, 0)
            """,
            (student["profile_id"], session_id, code, expires_at),
        )
        challenge_id = cur.lastrowid

    return {"challenge_id": challenge_id, "challenge_code": code, "expires_at": expires_at}


def _extract_digits_from_text(text: str) -> str:
    tokens = re.findall(r"[a-zA-Z0-9]+", text.lower())
    digits: list[str] = []
    for tok in tokens:
        if tok.isdigit():
            digits.extend(list(tok))
        elif tok in _WORD_TO_DIGIT:
            digits.append(_WORD_TO_DIGIT[tok])
    return "".join(digits)


def transcribe_digits(audio_bytes: bytes) -> str:
    """Transcribe spoken digits from WAV bytes using cached Faster-Whisper base.en."""
    wav, sr = _decode_audio(audio_bytes)
    if sr != 16000:
        import librosa

        wav = librosa.resample(wav, orig_sr=sr, target_sr=16000)
    try:
        model = _get_whisper()
        segments, _ = model.transcribe(wav, language="en", vad_filter=False)
        text = " ".join(seg.text for seg in segments).strip()
    except (MemoryError, RuntimeError, OSError) as exc:
        raise VoiceError(
            "Whisper speech-to-text ran out of memory on this machine. "
            "Please enter the 4-digit challenge code in the 'Optional typed fallback code' box and submit again."
        ) from exc
    return _extract_digits_from_text(text)


def verify_voice_challenge(
    student_user: dict[str, Any] | None,
    challenge_id: int,
    audio_bytes: bytes,
    typed_code: str | None = None,
    threshold: float | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Verify speaker embedding AND spoken/typed 4-digit single-use challenge."""
    student = require_role(student_user, "student")

    with get_connection(db_path) as conn:
        ch = conn.execute(
            "SELECT * FROM voice_challenges WHERE id = ? AND student_profile_id = ?",
            (challenge_id, student["profile_id"]),
        ).fetchone()
        if ch is None:
            raise VoiceError("Voice challenge not found.")
        if ch["used"] == 1:
            raise VoiceError("This voice challenge has already been used.")
        if datetime.fromisoformat(ch["expires_at"]) < datetime.now(timezone.utc):
            raise VoiceError("This voice challenge has expired. Request a new code.")

        vp = conn.execute(
            "SELECT encrypted_embedding FROM voice_profiles WHERE student_profile_id = ?",
            (student["profile_id"],),
        ).fetchone()
        if vp is None:
            raise VoiceError("No voice profile enrolled. Please enroll your voice first.")

    stored_bytes = settings.get_fernet().decrypt(bytes(vp["encrypted_embedding"]))
    stored_emb = np.frombuffer(stored_bytes, dtype=np.float32)
    probe_emb = extract_voice_embedding(audio_bytes)

    similarity = float(np.dot(stored_emb, probe_emb))
    cutoff = threshold if threshold is not None else settings.voice_match_threshold
    speaker_ok = similarity >= cutoff

    expected_code = ch["challenge_code"]
    if typed_code is not None:
        spoken_digits = typed_code.strip()
    else:
        spoken_digits = transcribe_digits(audio_bytes)

    digits_ok = expected_code in spoken_digits or spoken_digits == expected_code
    matched = speaker_ok and digits_ok
    with get_connection(db_path) as conn:
        conn.execute("UPDATE voice_challenges SET used = 1 WHERE id = ?", (challenge_id,))
    return {
        "matched": matched,
        "speaker_ok": speaker_ok,
        "digits_ok": digits_ok,
        "similarity": similarity,
        "threshold": cutoff,
        "transcribed_digits": spoken_digits,
    }


def delete_voice_profile(student_user: dict[str, Any] | None, db_path: Path | None = None) -> None:
    """Delete the logged-in student's stored voice embedding."""
    student = require_role(student_user, "student")
    with get_connection(db_path) as conn:
        conn.execute(
            "DELETE FROM voice_profiles WHERE student_profile_id = ?",
            (student["profile_id"],),
        )
