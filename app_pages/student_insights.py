"""Student attendance insights and shortage prediction calculator."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.analytics import calculate_shortage_prediction, get_student_dashboard_data
from app.auth import AuthorizationError, require_role

try:
    user = require_role(st.session_state.get("user"), "student")
except AuthorizationError as exc:
    st.error(str(exc))
    st.stop()

st.title("Attendance insights & shortage calculator", icon=":material/insights:")

target = st.slider("Required attendance target (%)", min_value=50, max_value=95, value=75, step=5)
dash = get_student_dashboard_data(user)

if not dash["per_subject"]:
    st.info("Join a subject first to see attendance insights and shortage predictions.")
    st.stop()

rows = []
for s in dash["per_subject"]:
    pred = calculate_shortage_prediction(s["conducted"], s["attended"], float(target))
    rows.append(
        {
            "Subject": f"{s['code']} — {s['name']}",
            "Conducted": s["conducted"],
            "Attended": s["attended"],
            "Current %": pred["current_pct"],
            "Status": pred["status"],
            "Must attend": pred["classes_to_attend"],
            "Can miss": pred["classes_can_miss"],
        }
    )

df = pd.DataFrame(rows)
st.dataframe(df, alt="Subject-wise attendance and shortage prediction")

st.bar_chart(
    df,
    x="Subject",
    y="Current %",
    alt="Subject-wise attendance percentage",
)

st.caption(f"Assumption: All upcoming classes are weighted equally toward the {target}% target.")
