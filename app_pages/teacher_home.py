"""Teacher dashboard, subjects, live session & map, analytics, review queue, and Excel export."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from app.analytics import export_attendance_excel, get_teacher_dashboard_data
from app.attendance import (
    AttendanceError,
    end_session,
    get_session_room_code,
    start_session,
)
from app.audit import AuditError, review_attendance_record, verify_audit_chain
from app.auth import AuthorizationError, require_role
from app.db import get_connection
from app.geo import build_geofence_map
from app.notifications import list_notifications
from app.subjects import (
    SubjectError,
    create_subject,
    generate_join_qr_png,
    get_subject_enrolled_students,
    revoke_join_code,
)
from components.geolocation import geolocation_widget

FIXED_GEOFENCE_METERS = 5.0

try:
    user = require_role(st.session_state.get("user"), "teacher")
except AuthorizationError as exc:
    st.error(str(exc))
    st.stop()

dash = get_teacher_dashboard_data(user)
counts = dash["counts"]
unread_notes = len(list_notifications(user["profile_id"], unread_only=True))

# Floating-style header card
with st.container(border=True):
    h_left, h_right = st.columns([3, 1], vertical_alignment="center")
    with h_left:
        st.markdown("### CampusPass · Teacher Dashboard")
        st.caption(
            f"Welcome back, **{user['full_name']}** (`{user.get('teacher_id', '')}`) · "
            f"{datetime.now().strftime('%A, %d %b %Y')}"
        )
    with h_right:
        st.caption(f"Unread notifications: **{unread_notes}**")
        st.caption(f"Active sessions: **{len(dash['active_sessions'])}**")

# Primary KPI cards
m1, m2, m3, m4 = st.columns(4)
m1.metric("Students present", counts["present"], border=True, height="stretch")
m2.metric("Active sessions", len(dash["active_sessions"]), border=True, height="stretch")
m3.metric("Pending review", counts["review"], border=True, height="stretch")
m4.metric("Face / Voice OK", f"{counts['face_ok']} / {counts['voice_ok']}", border=True, height="stretch")

section = st.segmented_control(
    "Teacher workspace",
    ["Live session & map", "Analytics", "Subjects & QR", "Review queue", "Export & audit"],
    default="Live session & map",
    key="tch_nav_section",
    width="stretch",
)

if section == "Live session & map":
    with st.container(border=True):
        st.subheader("Start a new attendance session")
        if not dash["subjects"]:
            st.info("Create a subject first in **Subjects & QR**.")
        else:
            c_left, c_right = st.columns(2)
            with c_left:
                subj_map = {f"{s['code']} — {s['name']}": s["id"] for s in dash["subjects"]}
                sel_subj = st.selectbox("Subject", list(subj_map.keys()), key="tch_sess_subj")
                mode = st.segmented_control(
                    "Verification mode",
                    ["face", "voice", "face+voice"],
                    default="face",
                    key="tch_sess_mode",
                )
            with c_right:
                radius = st.slider(
                    "Classroom geofence radius (metres)",
                    min_value=0.5,
                    max_value=10.0,
                    value=5.0,
                    step=0.5,
                    key="tch_sess_rad",
                )
                t_gps = geolocation_widget(key="tch_gps", button_label="Get teacher GPS location")

            if t_gps and not t_gps.get("error"):
                st.success(f"**GPS ready:** {t_gps['latitude']:.5f}, {t_gps['longitude']:.5f}")
            elif t_gps and t_gps.get("error"):
                st.error(f"**Location Unavailable ({t_gps.get('error_code')}):** {t_gps['error']}")

            if st.button("Start attendance session", type="primary", width="stretch", key="tch_start_btn"):
                if not t_gps or t_gps.get("error"):
                    st.error("Please capture your GPS location first.")
                else:
                    try:
                        start_session(
                            user,
                            subj_map[sel_subj],
                            mode or "face",
                            t_gps["latitude"],
                            t_gps["longitude"],
                            radius_meters=radius,
                        )
                        st.success(f"Session started with {radius:g}-metre classroom geofence.")
                        st.rerun()
                    except AttendanceError as exc:
                        st.error(str(exc))

    if dash["active_sessions"]:
        st.divider()
        st.subheader("Active sessions")
        for ses in dash["active_sessions"]:
            with st.container(border=True):
                code = get_session_room_code(user, ses["id"])
                top_l, top_r = st.columns([3, 1], vertical_alignment="center")
                with top_l:
                    st.markdown(
                        f"**{ses['subject_code']} — {ses['subject_name']}** · "
                        f"Mode: `{ses['mode']}` · **Classroom Geofence: {ses['radius_meters']:g} metres**"
                    )
                    st.caption(
                        f"Started: {ses['started_at']} · "
                        f"Present in this session: **{ses.get('present_count', 0)}** · "
                        f"Pending review: **{ses.get('review_count', 0)}**"
                    )
                with top_r:
                    @st.fragment(run_every="15s")
                    def _live_room_code(session_id: int = ses["id"]) -> None:
                        live_code = get_session_room_code(user, session_id)
                        st.metric("Rotating room code (30s)", live_code)

                    _live_room_code()
                if st.button("End session", key=f"end_ses_{ses['id']}"):
                    end_session(user, ses["id"])
                    st.rerun()

                with get_connection() as conn:
                    locs = [
                        dict(r)
                        for r in conn.execute(
                            """
                            SELECT lu.*, p.full_name
                            FROM location_updates lu
                            JOIN profiles p ON p.id = lu.student_profile_id
                            WHERE lu.session_id = ?
                            """,
                            (ses["id"],),
                        ).fetchall()
                    ]
                fmap = build_geofence_map(ses["teacher_lat"], ses["teacher_lon"], ses["radius_meters"], locs)
                st_folium(fmap, height=320, width="stretch", key=f"map_{ses['id']}")

elif section == "Analytics":
    st.subheader("Attendance analytics")
    records = dash["records"]
    if not records:
        st.info("No attendance records yet. Start a session to collect real analytics.")
    else:
        df = pd.DataFrame(records)
        c1, c2 = st.columns(2)
        with c1:
            with st.container(border=True):
                st.markdown("**Records by status**")
                status_counts = df["status"].value_counts().reset_index()
                status_counts.columns = ["Status", "Count"]
                st.bar_chart(status_counts, x="Status", y="Count", alt="Attendance records grouped by status")
        with c2:
            with st.container(border=True):
                st.markdown("**Records by subject**")
                subj_counts = df["subject_code"].value_counts().reset_index()
                subj_counts.columns = ["Subject", "Records"]
                st.bar_chart(subj_counts, x="Subject", y="Records", alt="Attendance records grouped by subject")

        st.subheader("Recent verification records")
        show_cols = [
            c
            for c in [
                "marked_date",
                "marked_time",
                "student_code",
                "student_name",
                "subject_code",
                "face_result",
                "voice_result",
                "location_result",
                "distance_meters",
                "risk_level",
                "status",
            ]
            if c in df.columns
        ]
        st.dataframe(df[show_cols], alt="Recent student verification records")

elif section == "Subjects & QR":
    st.subheader("Create subject")
    with st.form("create_subj_form"):
        c_n, c_c = st.columns(2)
        s_name = c_n.text_input("Subject name", key="new_subj_name")
        s_code = c_c.text_input("Subject code", key="new_subj_code")
        s_submit = st.form_submit_button("Create subject", type="primary")
    if s_submit:
        try:
            create_subject(user, s_name, s_code)
            st.success("Subject created.")
            st.rerun()
        except SubjectError as exc:
            st.error(str(exc))

    st.subheader("My subjects")
    for s in dash["subjects"]:
        with st.container(border=True):
            col_info, col_qr = st.columns([3, 1], vertical_alignment="center")
            with col_info:
                st.markdown(
                    f"**{s['code']} — {s['name']}**  \n"
                    f"Enrolled students: **{s.get('enrolled_count', 0)}** · Join code: `{s['join_code']}` · Revoked: `{bool(s['join_code_revoked'])}`"
                )
                if st.button("Revoke join code", key=f"rev_{s['id']}"):
                    revoke_join_code(user, s["id"], revoked=True)
                    st.rerun()
            with col_qr:
                qr_png = generate_join_qr_png(s["join_code"])
                st.image(qr_png, width=150, alt=f"QR join code for {s['code']}")

            with st.expander(f"Enrolled students ({s.get('enrolled_count', 0)})"):
                enrolled = get_subject_enrolled_students(user, s["id"])
                if enrolled:
                    st.dataframe(enrolled, alt=f"Students enrolled in {s['code']}")
                else:
                    st.info("No students enrolled in this subject yet.")

elif section == "Review queue":
    st.subheader("Pending review queue")
    if not dash["review_queue"]:
        st.info("No records awaiting review.")
    else:
        for r in dash["review_queue"]:
            with st.container(border=True):
                st.write(
                    f"**{r['student_name']}** ({r['student_code']}) — {r['subject_code']} · "
                    f"Risk: {r['risk_score']} ({r.get('risk_level', 'REVIEW')}) · "
                    f"Distance: {r['distance_meters']:.1f}m"
                )
                reason = st.text_input("Mandatory reason", key=f"rev_reason_{r['id']}")
                c_a, c_r = st.columns(2)
                if c_a.button("Approve", key=f"app_{r['id']}", width="stretch"):
                    try:
                        review_attendance_record(user, r["id"], "APPROVED", reason)
                        st.rerun()
                    except AuditError as exc:
                        st.error(str(exc))
                if c_r.button("Reject", key=f"rej_{r['id']}", width="stretch"):
                    try:
                        review_attendance_record(user, r["id"], "REJECTED", reason)
                        st.rerun()
                    except AuditError as exc:
                        st.error(str(exc))

elif section == "Export & audit":
    st.subheader("Export attendance")
    xlsx = export_attendance_excel(user)
    st.download_button(
        "Download Excel (.xlsx)",
        data=xlsx,
        file_name="campuspass_attendance.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        width="stretch",
    )
    st.divider()
    st.subheader("Audit log integrity")
    if st.button("Verify hash-chained audit log", key="verify_audit_btn"):
        ok, msg = verify_audit_chain()
        if ok:
            st.success(msg)
        else:
            st.error(msg)
