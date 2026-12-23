"""Student dashboard, subject enrollment, biometric enrollment, and attendance marking."""

from __future__ import annotations

import streamlit as st

from app.analytics import get_student_dashboard_data
from app.attendance import AttendanceError, submit_attendance
from app.auth import AuthorizationError, require_role
from app.db import get_connection
from app.face import FaceError, delete_face_profile, enroll_face
from app.subjects import SubjectError, decode_qr_from_image_bytes, join_subject_by_code
from app.voice import VoiceError, delete_voice_profile, enroll_voice, issue_voice_challenge
from components.geolocation import geolocation_widget

try:
    user = require_role(st.session_state.get("user"), "student")
except AuthorizationError as exc:
    st.error(str(exc))
    st.stop()

st.title("Student dashboard", icon=":material/school:")
st.caption(f"Signed in as {user['full_name']} ({user.get('student_id', '')})")

dash = get_student_dashboard_data(user)

total_conducted = sum(s["conducted"] for s in dash["per_subject"])
total_attended = sum(s["attended"] for s in dash["per_subject"])
total_missed = max(0, total_conducted - total_attended)
overall_pct = round((total_attended / total_conducted) * 100.0, 1) if total_conducted > 0 else 0.0

c1, c2, c3, c4 = st.columns(4)
c1.metric("Overall attendance", f"{overall_pct:.1f}%", border=True)
c2.metric("Classes attended", total_attended, border=True)
c3.metric("Classes missed", total_missed, border=True)
c4.metric("Subjects enrolled", len(dash["per_subject"]), border=True)

b_col1, b_col2 = st.columns(2)
b_col1.caption(f"Face biometrics: **{'Enrolled' if dash['face_enrolled'] else 'Not enrolled'}**")
b_col2.caption(f"Voice biometrics: **{'Enrolled' if dash['voice_enrolled'] else 'Not enrolled'}**")

tab_attend, tab_subjects, tab_bio, tab_history = st.tabs(
    ["Mark attendance", "Subjects & join", "Biometric enrollment", "History"]
)

with tab_attend:
    st.subheader("Active attendance sessions")
    with get_connection() as conn:
        active = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ses.id, ses.mode, ses.radius_meters, s.code, s.name
                FROM attendance_sessions ses
                JOIN subjects s ON s.id = ses.subject_id
                JOIN enrollments e ON e.subject_id = s.id
                WHERE e.student_profile_id = ?
                  AND ses.status = 'active'
                  AND NOT EXISTS (
                      SELECT 1 FROM attendance_records ar
                      WHERE ar.session_id = ses.id AND ar.student_profile_id = ?
                  )
                ORDER BY ses.started_at DESC
                """,
                (user["profile_id"], user["profile_id"]),
            ).fetchall()
        ]
    if not active:
        st.info("No active attendance sessions for your enrolled subjects right now.")
    else:
        options = {f"{a['code']} — {a['name']} (mode: {a['mode']}, {a['radius_meters']:.0f}m)": a for a in active}
        choice = st.selectbox("Select active session", list(options.keys()), key="stu_sess_select")
        sess = options[choice]

        room_code = st.text_input("Room code (6-digit TOTP from teacher)", key="stu_room_code")
        st.caption(f"Classroom Geofence: **{sess['radius_meters']:g} metres** (indoor smartphone GPS accuracy may vary).")
        gps_reading = geolocation_widget(key="stu_gps", button_label="Get my GPS location")
        if gps_reading and gps_reading.get("error"):
            st.warning(f"Location Unavailable ({gps_reading.get('error_code')}): {gps_reading['error']}")

        face_bytes = None
        if sess["mode"] in ("face", "face+voice"):
            cam = st.camera_input("Capture live face photo", key="stu_attend_cam")
            if cam is not None:
                face_bytes = cam.getvalue()

        voice_bytes = None
        typed_fallback = None
        if sess["mode"] in ("voice", "face+voice"):
            if st.button("Generate 4-digit voice challenge", key="stu_gen_ch"):
                ch = issue_voice_challenge(user, session_id=sess["id"])
                st.session_state["stu_voice_ch"] = ch
            ch = st.session_state.get("stu_voice_ch")
            if ch:
                st.info(f"Read aloud clearly: **{ch['challenge_code']}**")
                mic = st.audio_input("Record spoken 4-digit code", key="stu_attend_mic")
                if mic is not None:
                    voice_bytes = mic.getvalue()
                typed_fallback = st.text_input(
                    "Optional typed fallback code (leave empty to use Whisper)",
                    key="stu_typed_ch",
                )

        if st.button("Submit attendance", type="primary", width="stretch", key="stu_submit_att"):
            ch_id = st.session_state.get("stu_voice_ch", {}).get("challenge_id")
            try:
                res = submit_attendance(
                    user,
                    session_id=sess["id"],
                    room_code=room_code,
                    device_fingerprint=f"browser-{user['profile_id']}",
                    gps_dict=gps_reading,
                    face_image_bytes=face_bytes,
                    voice_challenge_id=ch_id,
                    voice_audio_bytes=voice_bytes,
                    voice_typed_code=typed_fallback.strip() if typed_fallback else None,
                )
                st.success(f"Attendance recorded: **{res['status']}** (risk score: {res['risk_score']})")
                st.dataframe(res["receipt"], alt="Per-gate verification receipt")
            except AttendanceError as exc:
                st.error(str(exc))
                if exc.receipt:
                    st.dataframe(exc.receipt, alt="Per-gate verification receipt")

with tab_subjects:
    st.subheader("Join a subject")
    join_code = st.text_input("Enter join code", key="stu_join_code")
    if st.button("Join with code", key="stu_join_btn"):
        try:
            res = join_subject_by_code(user, join_code)
            st.success(f"Enrolled in {res['code']} — {res['name']}")
            st.rerun()
        except SubjectError as exc:
            st.error(str(exc))

    qr_cam = st.camera_input("Or scan subject QR code", key="stu_qr_cam")
    if qr_cam is not None:
        try:
            decoded = decode_qr_from_image_bytes(qr_cam.getvalue())
            res = join_subject_by_code(user, decoded)
            st.success(f"Enrolled via QR in {res['code']} — {res['name']}")
            st.rerun()
        except SubjectError as exc:
            st.error(str(exc))

    st.subheader("My subjects")
    if dash["per_subject"]:
        st.dataframe(dash["per_subject"], alt="Per-subject attendance summary")
    else:
        st.info("You have not joined any subjects yet.")

with tab_bio:
    st.subheader("Biometric consent & enrollment")
    st.caption("CampusPass stores only encrypted embeddings, never raw photos or audio recordings.")
    consent = st.checkbox("I consent to storing my encrypted face and voice embeddings for attendance.", key="bio_consent")

    b1, b2 = st.columns(2)
    with b1:
        st.markdown("**Face enrollment**")
        f_cam = st.camera_input("Capture face sample", key="bio_face_cam")
        if st.button("Enroll face", key="bio_face_btn") and f_cam is not None:
            try:
                enroll_face(user, [f_cam.getvalue()], consent_given=consent)
                st.success("Face enrolled successfully.")
                st.rerun()
            except FaceError as exc:
                st.error(str(exc))
        if st.button("Delete my face data", key="bio_face_del"):
            delete_face_profile(user)
            st.success("Face embedding deleted.")
            st.rerun()

    with b2:
        st.markdown("**Voice enrollment**")
        v_mic = st.audio_input("Record a 2-second voice sample", key="bio_voice_mic")
        if st.button("Enroll voice", key="bio_voice_btn") and v_mic is not None:
            try:
                enroll_voice(user, [v_mic.getvalue()], consent_given=consent)
                st.success("Voice enrolled successfully.")
                st.rerun()
            except VoiceError as exc:
                st.error(str(exc))
        if st.button("Delete my voice data", key="bio_voice_del"):
            delete_voice_profile(user)
            st.success("Voice embedding deleted.")
            st.rerun()

with tab_history:
    st.subheader("Attendance history")
    if dash["history"]:
        st.dataframe(dash["history"], alt="Student attendance history")
    else:
        st.info("No attendance records yet.")
