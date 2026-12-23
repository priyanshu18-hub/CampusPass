"""Increment 4 tests: voice enrollment, random 4-digit challenge, expiry, replay, and invalid audio."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import soundfile as sf

from app.auth import register_student
from app.db import get_connection, init_db
from app.voice import (
    VoiceError,
    enroll_voice,
    issue_voice_challenge,
    verify_voice_challenge,
)


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_voice.db"
    init_db(db_file)
    return db_file


def _make_wav_bytes(freq: float = 220.0, duration: float = 1.0, amp: float = 0.2) -> bytes:
    sr = 16000
    t = np.linspace(0, duration, int(sr * duration), endpoint=False, dtype=np.float32)
    # Speech-like harmonic + syllabic modulation so webrtcvad detects active speech
    carrier = np.sin(2 * np.pi * freq * t) + 0.5 * np.sin(2 * np.pi * freq * 2.0 * t)
    envelope = 0.5 + 0.5 * np.sin(2 * np.pi * 4.0 * t)
    wav = (amp * carrier * envelope).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, wav, sr, format="WAV")
    return buf.getvalue()


def test_short_silent_invalid_audio_rejected(temp_db: Path) -> None:
    s1 = register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)

    with pytest.raises(VoiceError, match="Invalid audio"):
        enroll_voice(s1, [b"not-a-wav"], consent_given=True, db_path=temp_db)

    short_wav = _make_wav_bytes(duration=0.2)
    with pytest.raises(VoiceError, match="too short"):
        enroll_voice(s1, [short_wav], consent_given=True, db_path=temp_db)

    silent_wav = _make_wav_bytes(amp=0.0)
    with pytest.raises(VoiceError, match="too quiet"):
        enroll_voice(s1, [silent_wav], consent_given=True, db_path=temp_db)


def test_voice_challenge_accepts_correct_and_rejects_replay_wrong_expired(temp_db: Path) -> None:
    s1 = register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)
    wav_a = _make_wav_bytes(freq=220.0, duration=1.2, amp=0.2)

    enroll_voice(s1, [wav_a], consent_given=True, db_path=temp_db)
    ch1 = issue_voice_challenge(s1, db_path=temp_db)

    # Correct speaker + matching digits accepted
    with patch("app.voice.transcribe_digits", return_value=ch1["challenge_code"]):
        res = verify_voice_challenge(s1, ch1["challenge_id"], wav_a, threshold=0.80, db_path=temp_db)
        assert res["matched"] is True
        assert res["speaker_ok"] is True
        assert res["digits_ok"] is True

    # Replaying the same challenge_id rejected (single-use)
    with pytest.raises(VoiceError, match="already been used"):
        verify_voice_challenge(s1, ch1["challenge_id"], wav_a, db_path=temp_db)

    # Wrong digits rejected
    ch2 = issue_voice_challenge(s1, db_path=temp_db)
    wrong_code = "0000" if ch2["challenge_code"] != "0000" else "9999"
    with patch("app.voice.transcribe_digits", return_value=wrong_code):
        res_wrong = verify_voice_challenge(s1, ch2["challenge_id"], wav_a, threshold=0.80, db_path=temp_db)
        assert res_wrong["matched"] is False
        assert res_wrong["digits_ok"] is False

    # Expired challenge rejected
    ch3 = issue_voice_challenge(s1, db_path=temp_db)
    past = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    with get_connection(temp_db) as conn:
        conn.execute(
            "UPDATE voice_challenges SET expires_at = ? WHERE id = ?",
            (past, ch3["challenge_id"]),
        )
    with pytest.raises(VoiceError, match="expired"):
        verify_voice_challenge(s1, ch3["challenge_id"], wav_a, db_path=temp_db)
