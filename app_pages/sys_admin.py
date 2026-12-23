"""System administrator workspace."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.audit import verify_audit_chain
from app.auth import AuthorizationError, require_role
from app.db import check_db_health, get_connection
from app.departments import DepartmentError, create_department, list_departments

try:
    user = require_role(st.session_state.get("user"), "sys_admin")
except AuthorizationError as exc:
    st.error(str(exc))
    st.stop()

st.title("System administration", icon=":material/admin_panel_settings:")
st.caption(f"Signed in as {user['full_name']} (sys_admin)")

with get_connection() as conn:
    total_users = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
    total_teachers = conn.execute("SELECT COUNT(*) FROM profiles WHERE role = 'teacher'").fetchone()[0]
    total_students = conn.execute("SELECT COUNT(*) FROM profiles WHERE role = 'student'").fetchone()[0]
    lockouts = [dict(r) for r in conn.execute("SELECT * FROM login_attempts ORDER BY last_attempt_at DESC").fetchall()]
    audits = [dict(r) for r in conn.execute("SELECT id, actor_profile_id, action, details, created_at FROM audit_log ORDER BY id DESC LIMIT 100").fetchall()]

db_ok, db_msg = check_db_health()

m1, m2, m3, m4 = st.columns(4)
m1.metric("Total users", total_users, border=True)
m2.metric("Teachers", total_teachers, border=True)
m3.metric("Students", total_students, border=True)
m4.metric("Database", "Healthy" if db_ok else "Error", border=True)

tab_depts, tab_sec, tab_audit = st.tabs(["Departments", "Security events", "Audit logs"])

with tab_depts:
    with st.form("create_dept_form"):
        d_name = st.text_input("Department name", key="dept_name")
        d_code = st.text_input("Department code", key="dept_code")
        if st.form_submit_button("Create department", type="primary"):
            try:
                create_department(user, d_name, d_code)
                st.success("Department created.")
                st.rerun()
            except DepartmentError as exc:
                st.error(str(exc))
    st.dataframe(pd.DataFrame(list_departments()), alt="Institution departments")

with tab_sec:
    st.subheader("Failed login & lockout tracker")
    if lockouts:
        st.dataframe(pd.DataFrame(lockouts), alt="Login attempts and lockouts")
    else:
        st.info("No failed login attempts recorded.")

with tab_audit:
    if st.button("Verify hash-chained audit log", key="sys_verify_audit"):
        ok, msg = verify_audit_chain()
        if ok:
            st.success(msg)
        else:
            st.error(msg)
    if audits:
        st.dataframe(pd.DataFrame(audits), alt="Recent audit log entries")
    else:
        st.info("No audit log entries yet.")
