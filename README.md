# CampusPass — AI Attendance System (Face + Voice + GPS)

A reliable, offline-capable college mini-project (2026–27) for anti-proxy attendance verification using **Face Recognition**, **Voice Speaker Verification + Random 4-Digit Spoken Challenge**, **Rotating TOTP Room Code**, and **GPS Geofencing**.

## Features
- **Role-based Auth:** Student & Teacher registration/login with Argon2 password hashing and signed session tokens.
- **Subjects & QR Enrollment:** Teachers create subjects with expiring/revocable join codes and QR codes; students join via camera QR scan or typed code.
- **Biometric Privacy:** Explicit consent required; only Fernet-encrypted embeddings are stored (never raw photos or audio); one-click biometric data deletion.
- **8-Gate Anti-Proxy Engine:** Ordered gates (cheap checks first, AI last): active session -> enrollment -> no duplicate -> device binding -> 30s TOTP room code -> GPS accuracy & geofence -> face match -> voice + 4-digit challenge.
- **Risk Scoring & Audit:** Shared-device or edge-distance attempts are flagged `REVIEW` for teacher approval/rejection with mandatory reason; all actions are recorded in a SHA-256 hash-chained `audit_log`.
- **Dashboards & Export:** Student per-subject attendance percentages; Teacher live Folium geofence map, counts, review queue, and Excel (`.xlsx`) export.

## Setup & Run
1. Create virtual environment & install pinned dependencies:
   ```powershell
   python -m uv venv .venv
   python -m uv pip install --python .venv\Scripts\python.exe -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and set `APP_SECRET_KEY` / `FERNET_KEY`.
3. Cache models once while online:
   ```powershell
   .\.venv\Scripts\python.exe scripts\download_models.py
   ```
4. Start the demo over HTTPS (required for phone camera, mic, and GPS):
   ```powershell
   .\start_demo.bat
   ```
   Open `https://<your-lan-ip>:8501` on your phone/laptop and accept the self-signed certificate warning.

## Honest Limitations
- Browser GPS can be spoofed on rooted/developer-mode devices.
- Speaker matching + 4-digit challenge does not prove full acoustic liveness against sophisticated voice cloning.
- Straight-line Haversine distance does not account for multi-floor building height.

## Future Work (Out of Scope)
- MiniFASNet / AASIST anti-spoofing models, continuous presence pulses, adaptive per-student thresholds, GPU batched inference, native mobile app, LMS/ERP integration, Supabase Realtime.
