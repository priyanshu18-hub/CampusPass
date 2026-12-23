# CampusPass — Testing Report

## Automated Test Suite (`pytest`)
Run the full suite:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

### Executed Results
- `tests/test_increment0_health.py` (2 tests): `/health` page renders with DB, Fernet, TOTP, Face (`dlib` + OpenCV), Voice (`Resemblyzer`), and HTTPS cert checks passing.
- `tests/test_increment1_auth.py` (4 tests): Student/teacher registration, Argon2 login, wrong password rejection, duplicate email/ID rejection, and cross-role `AuthorizationError` guards.
- `tests/test_increment2_subjects.py` (2 tests): Subject creation, QR generation & OpenCV decoding, duplicate enrollment rejection, expired & revoked join code rejection.
- `tests/test_increment3_face.py` (3 tests): Dark/blurry image rejection, no-face/multiple-face rejection, encrypted embedding storage, same/different person verification, and biometric deletion.
- `tests/test_increment4_voice.py` (2 tests): Short/silent/invalid audio rejection, single-use 4-digit challenge acceptance, replay rejection, wrong-digits rejection, and expired challenge rejection.
- `tests/test_increment5_geo.py` (3 tests): Haversine distance accuracy, inside/outside/missing/denied/poor-accuracy GPS handling, location updates stopping after session end, and Folium map generation.
- `tests/test_increment6_attendance.py` (1 test): 8-gate anti-proxy engine (un-enrolled, wrong TOTP, outside geofence, face-only pass, duplicate rejection, ended session rejection).
- `tests/test_increment7_audit.py` (1 test): Shared-device `REVIEW` flagging, mandatory review reason, and SHA-256 hash-chain tamper detection.
- `tests/test_increment8_dashboards.py` (1 test): Student percentage maths, teacher DB counts, cross-user isolation, and `openpyxl` Excel export verification.

## Manual Tests Pending (Hardware / Network)
- Open `https://<LAN-IP>:8501/health` on laptop and phone over hotspot, accept self-signed cert, and verify live camera, microphone, and GPS readings.
- End-to-end two-device rehearsal (teacher on laptop, student on phone over Wi-Fi/hotspot and mobile data).
