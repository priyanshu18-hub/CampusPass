"""CampusPass — AI Attendance System (Face + Voice + GPS)."""

from __future__ import annotations

import streamlit as st

from app.auth import AuthError, get_user_by_profile_id, verify_session_token
from app.db import init_db

st.set_page_config(
    page_title="CampusPass — AI Attendance",
    page_icon="assets/logo.png",
    layout="wide",
)

# Replace Streamlit's sidebar toggle raw ligature text with crisp inline SVG icons
# (prevents "double_arrow_right" from showing when Material Symbols font fails to load).
st.html(
    """
    <style>
      [data-testid="stExpandSidebarButton"] span,
      [data-testid="stSidebarCollapseButton"] span {
        font-size: 0 !important;
        color: transparent !important;
        width: 20px !important;
        height: 20px !important;
        display: inline-block !important;
        background-repeat: no-repeat !important;
        background-position: center !important;
        background-size: 18px 18px !important;
      }
      [data-testid="stExpandSidebarButton"] {
        background: #29231F !important;
        border-radius: 10px !important;
        padding: 4px !important;
        box-shadow: 0 4px 12px rgba(41, 35, 31, 0.16) !important;
      }
      [data-testid="stExpandSidebarButton"] span {
        background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='20' height='20' viewBox='0 0 24 24' fill='none' stroke='%23FFFCF7' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m13 17 5-5-5-5'/%3E%3Cpath d='m6 17 5-5-5-5'/%3E%3C/svg%3E") !important;
      }
      [data-testid="stSidebarCollapseButton"] span {
        background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='20' height='20' viewBox='0 0 24 24' fill='none' stroke='%23FFFCF7' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m11 17-5-5 5-5'/%3E%3Cpath d='m18 17-5-5 5-5'/%3E%3C/svg%3E") !important;
      }
    </style>
    """
)

init_db()

if "user" not in st.session_state:
    st.session_state["user"] = None
if "auth_token" not in st.session_state:
    st.session_state["auth_token"] = None

# Restore signed session across browser refreshes via query param token
if st.session_state["user"] is None and "token" in st.query_params:
    token = st.query_params["token"]
    try:
        payload = verify_session_token(token)
        restored_user = get_user_by_profile_id(payload["profile_id"])
        if restored_user:
            st.session_state["user"] = restored_user
            st.session_state["auth_token"] = token
        else:
            del st.query_params["token"]
    except AuthError:
        del st.query_params["token"]

if st.session_state["auth_token"] and st.session_state["user"]:
    try:
        verify_session_token(st.session_state["auth_token"])
    except AuthError:
        st.session_state["user"] = None
        st.session_state["auth_token"] = None
        if "token" in st.query_params:
            del st.query_params["token"]

user = st.session_state["user"]

if user:
    with st.sidebar:
        st.caption(f"Signed in as **{user['full_name']}** (`{user['role']}`)")
        if st.button("Sign out", icon="🚪", width="stretch"):
            st.session_state["user"] = None
            st.session_state["auth_token"] = None
            if "token" in st.query_params:
                del st.query_params["token"]
            st.rerun()

pages: list[st.Page] = []
if not user:
    pages.append(
        st.Page(
            "app_pages/login.py",
            title="Sign in",
            icon="🔐",
            url_path="login",
            default=True,
        )
    )
elif user["role"] == "student":
    pages.extend(
        [
            st.Page("app_pages/student_home.py", title="Overview & attendance", icon="🎓", url_path="student", default=True),
            st.Page("app_pages/student_insights.py", title="Attendance insights", icon="📊", url_path="insights"),
            st.Page("app_pages/notifications.py", title="Notifications", icon="🔔", url_path="notifications"),
        ]
    )
elif user["role"] == "teacher":
    pages.extend(
        [
            st.Page("app_pages/teacher_home.py", title="Teacher dashboard", icon="📋", url_path="teacher", default=True),
            st.Page("app_pages/notifications.py", title="Notifications", icon="🔔", url_path="notifications"),
        ]
    )
elif user["role"] == "dept_admin":
    pages.extend(
        [
            st.Page("app_pages/dept_admin.py", title="Department admin", icon="🏛️", url_path="dept_admin", default=True),
            st.Page("app_pages/notifications.py", title="Notifications", icon="🔔", url_path="notifications"),
        ]
    )
elif user["role"] == "sys_admin":
    pages.extend(
        [
            st.Page("app_pages/sys_admin.py", title="System admin", icon="⚙️", url_path="sys_admin", default=True),
            st.Page("app_pages/dept_admin.py", title="Departments", icon="🏛️", url_path="dept_admin"),
            st.Page("app_pages/notifications.py", title="Notifications", icon="🔔", url_path="notifications"),
        ]
    )

if user and user["role"] == "sys_admin":
    pages.append(
        st.Page(
            "app_pages/health.py",
            title="System health",
            icon="🩺",
            url_path="health",
            help="Check database, AI models, encryption, TOTP, camera, microphone, and GPS.",
        )
    )

page = st.navigation(pages)
page.run()
