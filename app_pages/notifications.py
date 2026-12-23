"""In-app notifications center."""

from __future__ import annotations

import streamlit as st

from app.notifications import list_notifications, mark_notifications_read

user = st.session_state.get("user")
if not user:
    st.error("Authentication required.")
    st.stop()

st.title("Notifications", icon=":material/notifications:")

notes = list_notifications(user["profile_id"])
if st.button("Mark all as read", icon=":material/done_all:", disabled=not notes):
    mark_notifications_read(user["profile_id"])
    st.rerun()

if not notes:
    st.info("You have no notifications.")
else:
    for n in notes:
        badge = "Unread" if n["is_read"] == 0 else "Read"
        with st.container(border=True):
            st.markdown(f"**{n['title']}** · `{badge}` · {n['created_at']}")
            st.write(n["message"])
