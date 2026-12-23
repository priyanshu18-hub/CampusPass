# CampusPass — Project Progress

## Final Chosen Stack
- **UI:** Streamlit `1.68.0` (`st.navigation` + `app_pages/`)
- **Browser Camera & Mic:** Native `st.camera_input` and `st.audio_input`
- **Browser GPS:** Custom Streamlit v2 component (`components/geolocation.py` via `st.components.v2.component`)
- **Face:** `dlib-bin==20.0.1.post1` + `opencv-python==5.1.0.95`
- **Voice:** `resemblyzer==0.1.4` (`webrtcvad-wheels==2.0.14.post1`, `librosa==1.0.1`, `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1`)
- **Spoken Digits:** `faster-whisper==1.2.1` (`base.en` cached in `models/whisper/`)
- **Database:** SQLite fallback (`data/campuspass.db`) by default; PostgreSQL supported via `DATABASE_URL`
- **Auth & Crypto:** `argon2-cffi==25.1.0`, `cryptography==51.0.1` (Fernet), `pyotp==2.12.5`
- **Maps, QR, Export, Tests:** `folium==1.0.0`, `streamlit-folium==0.28.1`, `qrcode==8.3.1`, `pandas==3.1.2`, `openpyxl==3.1.5`, `pytest==9.2.0`

## Increment 0: Environment and go/no-go risk check — DONE
- **Done:**
  - Created `.venv` (Python 3.12.0rc3), pinned `requirements.txt`, `.env.example`, `.gitignore`, `app/config.py`, `app/db.py`.
  - Generated self-signed HTTPS cert in `certs/` (`scripts/generate_cert.py`).
  - Cached Resemblyzer and Faster-Whisper `base.en` locally (`scripts/download_models.py`).
  - Built `/health` page (`streamlit_app.py`, `app_pages/health.py`) and CCv2 geolocation component (`components/geolocation.py`).
  - Executed `pytest tests/test_increment0_health.py -v`: **2 passed in 22.60s** (DB, Fernet, TOTP, dlib+OpenCV, Resemblyzer, HTTPS cert).
- **Decisions:**
  - Used SQLite fallback (`data/campuspass.db`) because local PostgreSQL 18 requires password auth (`fe_sendauth: no password supplied`). Schema will remain PostgreSQL-compatible.
  - Installed `webrtcvad-wheels` + `resemblyzer --no-deps` + `librosa` to avoid MSVC build tools requirement on Windows.
  - Set `TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD=1` in `app/config.py` so PyTorch 2.16 loads Resemblyzer's legacy `pretrained.pt`.
- **Manual test pending:**
  - Open `https://<LAN-IP>:8501/health` on laptop and phone over hotspot, accept self-signed cert warning, and verify live camera, microphone, and GPS readings.
- **Next step:** Increment 1 — Database schema, auth, and role-based access control.

## Increment 1: Database, auth, roles — DONE
- **Done:**
  - Created `database/schema.sql` with all tables, foreign keys, unique constraints, CHECK constraints, and indexes.
  - Added `init_db()` in `app/db.py`.
  - Built `app/auth.py` with Argon2 password hashing, signed `itsdangerous` session tokens, student/teacher registration, login, input validation, and `require_role()`.
  - Built `app_pages/login.py`, `app_pages/student_home.py`, `app_pages/teacher_home.py`, and role-based `st.navigation` in `streamlit_app.py`.
  - Executed `pytest tests/test_increment0_health.py tests/test_increment1_auth.py -v`: **6 passed in 10.45s**.
- **Next step:** Increment 2 — Subjects and enrollment (QR + typed join code, expiry, revoke, no duplicates).

## Increment 2: Subjects and enrollment — DONE
- **Done:**
  - Built `app/subjects.py` (create/edit/delete subjects, QR PNG generation, OpenCV `QRCodeDetector` decoding, join-code expiry & revocation, duplicate enrollment prevention, teacher/student scoped listings).
  - Executed `pytest tests/test_increment2_subjects.py -v`: **2 passed in 1.71s**.
- **Next step:** Increment 3 — Face recognition (consent, multi-sample enrolment, encrypted embeddings, quality checks).

## Increment 3: Face recognition — DONE
- **Done:**
  - Built `app/face.py` (brightness/blur quality checks, `dlib` single-face detection, 128-D normalized embedding, Fernet encryption at rest, consent enforcement, delete biometric data, student-only verification).
  - Executed `pytest tests/test_increment3_face.py -v`: **3 passed in 1.43s**.
- **Manual test pending:** Live camera capture verification on laptop/phone.
- **Next step:** Increment 4 — Voice recognition + random 4-digit spoken challenge.

## Increment 4: Voice recognition + random challenge — DONE
- **Done:**
  - Built `app/voice.py` (Resemblyzer 256-D embeddings, Fernet encryption, short/silent/invalid audio rejection, single-use 4-digit challenge with 120s expiry, Faster-Whisper `base.en` digit transcription + typed fallback).
  - Executed `pytest tests/test_increment4_voice.py -v`: **2 passed in 5.80s**.
- **Manual test pending:** Live microphone spoken-digit test with Faster-Whisper.
- **Next step:** Increment 5 — GPS, Haversine distance, geofence, and Folium live map.

## Increment 5: GPS, distance, geofence, live map — DONE
- **Done:**
  - Built `app/geo.py` (Haversine straight-line distance, GPS validation & accuracy check, geofence check, session-active location updates, Folium map builder).
  - Executed `pytest tests/test_increment5_geo.py -v`: **3 passed in 7.34s**.
- **Manual test pending:** Live browser GPS reading on phone/laptop over HTTPS.
- **Next step:** Increment 6 — Attendance engine with 8 ordered anti-proxy gates.

## Increment 6: Attendance engine with anti-proxy gates — DONE
- **Done:**
  - Built `app/attendance.py` (`start_session`, `end_session`, `get_session_room_code`, `submit_attendance` with 8 ordered gates, per-gate receipt, device binding, TOTP room code, mode handling).
  - Executed `pytest tests/test_increment6_attendance.py -v`: **1 passed in 4.44s**.
- **Next step:** Increment 7 — Risk scoring, review queue, and hash-chained audit log.

## Increment 7: Risk scoring, review, audit — DONE
- **Done:**
  - Built `app/audit.py` (`append_audit`, `verify_audit_chain`, `review_attendance_record` with mandatory reason).
  - Executed `pytest tests/test_increment7_audit.py -v`: **1 passed in 4.50s**.
- **Next step:** Increment 8 — Student & teacher dashboards, history, and Excel/CSV export.

## Increment 8: Dashboards, history, export — DONE
- **Done:**
  - Built `app/analytics.py` (student per-subject conducted/attended/percentage, teacher counts & review queue, Excel `.xlsx` export).
  - Updated `app_pages/student_home.py` and `app_pages/teacher_home.py` with full interactive dashboards, QR/code enrollment, biometric consent/enrollment/delete, live session & Folium map, review queue, and Excel download.
  - Executed `pytest tests/test_increment8_dashboards.py -v`: **1 passed in 6.61s**.
- **Next step:** Increment 9 — Hardening, full pytest run, and error handling.

## Increment 9 & 10: Hardening, full test run, and demo readiness — DONE
- **Done:**
  - Executed full `pytest -v` suite: **19 passed in 16.29s** across all increments (0–8).
  - Created `scripts/seed_demo.py`, `start_demo.bat`, `README.md`, and `TESTING.md`.
- **Manual tests pending:**
  - Live HTTPS rehearsal on laptop + phone over hotspot/mobile data (`start_demo.bat`).

## Product Upgrade (4 Roles, Risk Engine, Shortage Calculator, SaaS UI) — DONE
- **Done:**
  - Added `database/migrations/001_upgrade.sql` (departments, notifications, login_attempts, attendance_corrections, `risk_level`, `risk_reasons`).
  - Enhanced `app/auth.py` with 4 roles (`student`, `teacher`, `dept_admin`, `sys_admin`), login rate limiting/lockout (5 attempts -> 5 min), and password reset.
  - Added `app/risk.py` (explainable risk scoring with `LOW`/`MEDIUM`/`HIGH`/`REVIEW`), `app/departments.py`, and `app/notifications.py`.
  - Enhanced `app/audit.py` with `correct_attendance_record` (preserves history) and `app/analytics.py` with `calculate_shortage_prediction`.
  - Added `.streamlit/config.toml` dark navy/indigo SaaS theme, redesigned `app_pages/login.py`, and added `app_pages/student_insights.py`, `app_pages/notifications.py`, `app_pages/dept_admin.py`, and `app_pages/sys_admin.py`.
  - Executed `.\.venv\Scripts\python.exe -m pytest -v`: **23 passed in 18.32s**.

## Update: Fixed 5-metre GPS Geofence — DONE
- **Done:**
  - Updated `.env.example` and `app/config.py` (`DEFAULT_GEOFENCE_RADIUS_METERS=5.0`).
  - Updated `app/attendance.py` (`start_session`) to enforce `settings.default_geofence_radius_meters` (5m) on all new sessions.
  - Updated `app_pages/teacher_home.py` and `app_pages/student_home.py` to remove 50m/100m/200m/500m options, display **Classroom Geofence: 5 metres**, and show reported GPS accuracy + indoor GPS limitation notice.
  - Added `tests/test_5m_geofence.py` and ran full `pytest -v`.
