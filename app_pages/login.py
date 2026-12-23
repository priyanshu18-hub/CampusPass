"""Split-screen SaaS login, registration, and password reset page."""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st

from app.auth import (
    AuthError,
    login_user,
    register_student,
    register_teacher,
    reset_password,
    verify_student_email,
)

_LOGO_PATH = Path(__file__).resolve().parent.parent / "assets" / "logo.png"
_LOGO_B64 = base64.b64encode(_LOGO_PATH.read_bytes()).decode("ascii") if _LOGO_PATH.exists() else ""

st.html(
    """
    <style>
      .stMainBlockContainer {
        max-width: 1100px;
        padding-top: 4.5rem;
        padding-bottom: 3rem;
      }
      /* Floating auth card on the right column */
      [data-testid="stVerticalBlockBorderWrapper"] {
        background: #FFFCF7 !important;
        border: 1px solid #E2D8C8 !important;
        border-radius: 18px !important;
        padding: 1.35rem 1.4rem !important;
        box-shadow: 0 18px 42px rgba(41, 35, 31, 0.08), 0 4px 12px rgba(41, 35, 31, 0.04) !important;
        transition: transform 0.22s ease, box-shadow 0.22s ease !important;
      }
      [data-testid="stVerticalBlockBorderWrapper"]:hover {
        transform: translateY(-3px);
        box-shadow: 0 24px 52px rgba(41, 35, 31, 0.11), 0 6px 16px rgba(41, 35, 31, 0.05) !important;
      }
      .cp-brand {
        display: flex;
        align-items: center;
        gap: 0.75rem;
        margin-bottom: 0.85rem;
      }
      .cp-logo {
        width: 52px;
        height: 52px;
        border-radius: 12px;
        background: #FFFCF7;
        border: 1px solid #E2D8C8;
        padding: 3px;
        display: flex;
        align-items: center;
        justify-content: center;
        box-shadow: 0 6px 16px rgba(41, 35, 31, 0.12);
        flex-shrink: 0;
      }
      .cp-logo img {
        width: 100%;
        height: 100%;
        object-fit: contain;
        border-radius: 8px;
      }
      .cp-wordmark {
        font-size: 2.15rem;
        font-weight: 800;
        letter-spacing: -0.03em;
        color: #29231F;
        line-height: 1;
      }
      .cp-tagline {
        font-size: 1.35rem;
        font-weight: 700;
        letter-spacing: -0.02em;
        color: #29231F;
        line-height: 1.3;
        margin: 0.25rem 0 0.75rem 0;
      }
      .cp-sub {
        color: #6B6158;
        font-size: 0.98rem;
        line-height: 1.6;
        margin-bottom: 1.25rem;
      }
      .cp-features {
        list-style: none;
        padding: 0;
        margin: 0 0 1.4rem 0;
        display: flex;
        flex-direction: column;
        gap: 0.55rem;
      }
      .cp-features li {
        display: flex;
        align-items: flex-start;
        gap: 0.6rem;
        color: #29231F;
        font-size: 0.94rem;
        line-height: 1.45;
      }
      .cp-dot {
        width: 8px;
        height: 8px;
        border-radius: 999px;
        background: #E87924;
        margin-top: 0.42rem;
        flex-shrink: 0;
      }
      .cp-privacy {
        background: #FFFCF7;
        border: 1px solid #E2D8C8;
        border-left: 4px solid #16855A;
        border-radius: 14px;
        padding: 1rem 1.1rem;
        box-shadow: 0 10px 26px rgba(41, 35, 31, 0.06);
        transition: transform 0.22s ease, box-shadow 0.22s ease;
      }
      .cp-privacy:hover {
        transform: translateY(-2px);
        box-shadow: 0 14px 32px rgba(41, 35, 31, 0.09);
      }
      .cp-privacy-title {
        font-size: 0.85rem;
        font-weight: 700;
        color: #16855A;
        margin-bottom: 0.25rem;
      }
      .cp-privacy-body {
        font-size: 0.87rem;
        color: #5C534A;
        line-height: 1.45;
      }
    </style>
    """
)

left, right = st.columns([1.15, 1.0], gap="large", vertical_alignment="center")

with left:
    st.html(
        f"""
        <div class="cp-brand">
          <div class="cp-logo">
            <img src="data:image/png;base64,{_LOGO_B64}" alt="BMSITM logo" />
          </div>
          <div class="cp-wordmark">CampusPass</div>
        </div>
        <div class="cp-tagline">AI-powered smart attendance &amp; anti-proxy platform</div>
        <div class="cp-sub">
          Multi-layer attendance verification designed for educational institutions — fast, transparent, and privacy-first.
        </div>
        <ul class="cp-features">
          <li><span class="cp-dot"></span><span><strong>Face recognition</strong> with quality &amp; single-face checks</span></li>
          <li><span class="cp-dot"></span><span><strong>Voice speaker verification</strong> + random 4-digit spoken challenge</span></li>
          <li><span class="cp-dot"></span><span><strong>GPS geofencing</strong> + 30-second rotating TOTP room codes</span></li>
          <li><span class="cp-dot"></span><span><strong>Explainable risk scoring</strong> &amp; hash-chained audit logs</span></li>
        </ul>
        <div class="cp-privacy">
          <div class="cp-privacy-title">Biometric privacy</div>
          <div class="cp-privacy-body">
            CampusPass never stores raw photos or audio recordings — only Fernet-encrypted biometric embeddings with explicit student consent.
          </div>
        </div>
        """
    )

with right:
    with st.container(border=True):
        login_tab, reg_tab, reset_tab = st.tabs(["Sign in", "Register", "Reset password"])

        with login_tab:
            with st.form("login_form", border=False):
                email = st.text_input("Email", key="login_email", placeholder="you@campuspass.edu")
                password = st.text_input("Password", type="password", key="login_password", placeholder="Enter your password")
                submitted = st.form_submit_button("Sign in", type="primary", width="stretch")

            if submitted:
                try:
                    with st.spinner("Authenticating..."):
                        result = login_user(email, password)
                    st.session_state["user"] = result["user"]
                    st.session_state["auth_token"] = result["token"]
                    st.query_params["token"] = result["token"]
                    st.rerun()
                except AuthError as exc:
                    st.error(str(exc))

        with reg_tab:
            role_choice = st.segmented_control(
                "Account role",
                ["student", "teacher"],
                default="student",
                key="reg_role",
            )
            with st.form("register_form", border=False):
                reg_name = st.text_input("Full name", key="reg_name")
                reg_email = st.text_input("Email", key="reg_email")
                reg_pw = st.text_input("Password (min 6 chars)", type="password", key="reg_pw")
                if role_choice == "teacher":
                    reg_code = st.text_input("Teacher ID", key="reg_tid")
                    reg_dept = st.text_input("Department", key="reg_dept")
                    reg_sem = ""
                else:
                    reg_code = st.text_input("Student ID", key="reg_sid")
                    reg_dept = st.text_input("Department", key="reg_dept")
                    reg_sem = st.text_input("Semester", key="reg_sem")
                    st.caption("Students must register with an institutional `@bmsit.in` email.")

                reg_submit = st.form_submit_button("Create account", type="primary", width="stretch")

            if reg_submit:
                try:
                    if role_choice == "teacher":
                        register_teacher(reg_email, reg_name, reg_pw, reg_code, reg_dept)
                        st.success("Teacher account created! Switch to Sign in to continue.")
                    else:
                        email_lower = reg_email.strip().lower()
                        if not email_lower.endswith("@bmsit.in"):
                            raise AuthError("Students must register using an institutional @bmsit.in email address.")
                        res = register_student(email_lower, reg_name, reg_pw, reg_code, reg_dept, reg_sem)
                        st.session_state["pending_verify_email"] = email_lower
                        if res.get("email_sent"):
                            st.success(f"Verification OTP emailed to **{email_lower}**. Enter it below.")
                        else:
                            st.info(
                                f"SMTP is not configured on this server. Use this Demo OTP for **{email_lower}**: `{res['verification_otp']}`"
                            )
                except AuthError as exc:
                    st.error(str(exc))

            if st.session_state.get("pending_verify_email"):
                with st.form("verify_email_form", border=False):
                    v_email = st.text_input(
                        "Student email to verify",
                        value=st.session_state["pending_verify_email"],
                        key="verify_email_input",
                    )
                    v_otp = st.text_input("6-digit verification OTP", key="verify_otp_input")
                    if st.form_submit_button("Verify email", type="primary", width="stretch"):
                        try:
                            verify_student_email(v_email, v_otp)
                            st.session_state.pop("pending_verify_email", None)
                            st.success("Email verified! You can now sign in.")
                        except AuthError as exc:
                            st.error(str(exc))

        with reset_tab:
            with st.form("reset_form", border=False):
                r_email = st.text_input("Registered email", key="reset_email")
                r_pw = st.text_input("New password (min 6 chars)", type="password", key="reset_pw")
                r_submit = st.form_submit_button("Reset password", width="stretch")
            if r_submit:
                try:
                    reset_password(r_email, r_pw)
                    st.success("Password updated. You can now sign in.")
                except AuthError as exc:
                    st.error(str(exc))
