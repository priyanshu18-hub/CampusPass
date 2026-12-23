"""Department administrator workspace."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.auth import AuthorizationError, require_role
from app.db import get_connection

try:
    user = require_role(st.session_state.get("user"), ("dept_admin", "sys_admin"))
except AuthorizationError as exc:
    st.error(str(exc))
    st.stop()

st.title("Department administration", icon=":material/domain:")
st.caption(f"Signed in as {user['full_name']} ({user['role']})")

with get_connection() as conn:
    teachers = [
        dict(r)
        for r in conn.execute(
            """
            SELECT p.id, p.full_name, p.email, t.teacher_id, t.department
            FROM profiles p JOIN teachers t ON t.profile_id = p.id
            ORDER BY p.full_name
            """
        ).fetchall()
    ]
    students = [
        dict(r)
        for r in conn.execute(
            """
            SELECT p.id, p.full_name, p.email, s.student_id, s.department, s.semester
            FROM profiles p JOIN students s ON s.profile_id = p.id
            ORDER BY p.full_name
            """
        ).fetchall()
    ]
    subjects = [
        dict(r)
        for r in conn.execute(
            "SELECT id, code, name, created_at FROM subjects ORDER BY code"
        ).fetchall()
    ]

c1, c2, c3 = st.columns(3)
c1.metric("Teachers", len(teachers), border=True)
c2.metric("Students", len(students), border=True)
c3.metric("Subjects", len(subjects), border=True)

tab_t, tab_s, tab_sub = st.tabs(["Teachers", "Students", "Subjects"])
with tab_t:
    st.dataframe(pd.DataFrame(teachers), alt="Department teachers")
with tab_s:
    st.dataframe(pd.DataFrame(students), alt="Department students")
with tab_sub:
    st.dataframe(pd.DataFrame(subjects), alt="Department subjects")
