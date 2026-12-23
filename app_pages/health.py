"""System health & Increment 0 go/no-go risk check page."""

from __future__ import annotations

import numpy as np
import pyotp
import streamlit as st

from app.config import settings
from app.db import check_db_health
from components.geolocation import geolocation_widget

st.title("System health", icon=":material/health_and_safety:")
st.caption("Increment 0 go/no-go check: database, AI models, encryption, TOTP, camera, mic, GPS.")

col1, col2 = st.columns(2)

with col1:
    st.subheader("Backend & crypto checks")

    db_ok, db_msg = check_db_health()
    if db_ok:
        st.success(f"PASS — Database: {db_msg}")
    else:
        st.error(f"FAIL — Database: {db_msg}")

    try:
        fernet = settings.get_fernet()
        sample = b"campuspass-biometric-test"
        roundtrip = fernet.decrypt(fernet.encrypt(sample))
        if roundtrip == sample:
            st.success("PASS — Fernet encryption round-trip")
        else:
            st.error("FAIL — Fernet encryption mismatch")
    except Exception as exc:
        st.error(f"FAIL — Fernet encryption: {exc}")

    try:
        secret = pyotp.random_base32()
        totp = pyotp.TOTP(secret, interval=30)
        code = totp.now()
        if totp.verify(code):
            st.success(f"PASS — TOTP generation & verify (code: {code})")
        else:
            st.error("FAIL — TOTP verify failed")
    except Exception as exc:
        st.error(f"FAIL — TOTP: {exc}")

with col2:
    st.subheader("AI / ML library checks")

    try:
        import cv2
        import dlib

        detector = dlib.get_frontal_face_detector()
        blank = np.zeros((120, 120, 3), dtype=np.uint8)
        _ = detector(blank, 0)
        st.success(f"PASS — Face: dlib {dlib.__version__} + OpenCV {cv2.__version__}")
    except Exception as exc:
        st.error(f"FAIL — Face (dlib/OpenCV): {exc}")

    try:
        from resemblyzer import VoiceEncoder, preprocess_wav

        encoder = VoiceEncoder()
        sr = 16000
        t = np.linspace(0, 1.0, sr, endpoint=False, dtype=np.float32)
        wav = 0.1 * np.sin(2 * np.pi * 220 * t)
        processed = preprocess_wav(wav, source_sr=sr)
        emb = encoder.embed_utterance(processed)
        st.success(f"PASS — Voice: Resemblyzer embedding shape {emb.shape}")
    except Exception as exc:
        st.error(f"FAIL — Voice (Resemblyzer): {exc}")

    try:
        from faster_whisper import WhisperModel  # noqa: F401

        whisper_dir = settings.model_cache_dir / "whisper"
        cached = whisper_dir.exists() and any(whisper_dir.iterdir())
        if cached:
            st.success("PASS — Whisper (optional): faster-whisper installed & cached")
        else:
            st.warning("WARN — Whisper (optional): installed, run scripts/download_models.py to cache")
    except Exception as exc:
        st.info(f"INFO — Whisper (optional) unavailable, will use typed challenge fallback: {exc}")

st.divider()
st.subheader("Browser hardware checks (camera, microphone, GPS)")
st.caption("On phones over LAN/hotspot, ensure you are accessing via HTTPS and accept the self-signed certificate.")

hw1, hw2, hw3 = st.columns(3)

with hw1:
    cam_img = st.camera_input("Camera capture test", key="health_cam")
    if cam_img is not None:
        st.success(f"PASS — Camera frame received ({cam_img.size} bytes)")
    else:
        st.info("Pending — Click 'Take Photo' to test camera")

with hw2:
    mic_audio = st.audio_input("Microphone capture test", key="health_mic")
    if mic_audio is not None:
        st.success(f"PASS — Mic audio received ({mic_audio.size} bytes)")
    else:
        st.info("Pending — Record a short clip to test microphone")

with hw3:
    st.markdown("**GPS location test**")
    loc = geolocation_widget(key="health_gps", button_label="Test GPS reading")
    if loc and not loc.get("error"):
        st.success(
            f"PASS — GPS: {loc['latitude']:.5f}, {loc['longitude']:.5f} (±{loc['accuracy']:.1f} m)"
        )
    elif loc and loc.get("error"):
        st.error(f"FAIL — GPS ({loc.get('error_code')}): {loc['error']}")
    else:
        st.info("Pending — Click 'Test GPS reading' and allow location permission")
