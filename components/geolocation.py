"""Browser GPS geolocation component using Streamlit Custom Components v2."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import streamlit as st

_GEO_HTML = """
<div class="cp-geo-box">
  <div class="cp-geo-row">
    <button id="cp-geo-btn" type="button">Refresh location</button>
    <span id="cp-geo-status" class="cp-geo-status">Location not requested yet.</span>
  </div>
</div>
"""

_GEO_CSS = """
.cp-geo-box {
  font-family: var(--st-font, sans-serif);
  color: var(--st-text-color, #262730);
  padding: 0.25rem 0;
}
.cp-geo-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  flex-wrap: wrap;
}
#cp-geo-btn {
  background: var(--st-primary-color, #ff4b4b);
  color: #ffffff;
  border: none;
  border-radius: var(--st-base-radius, 0.5rem);
  padding: 0.45rem 0.9rem;
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
}
#cp-geo-btn:disabled {
  opacity: 0.6;
  cursor: wait;
}
.cp-geo-status {
  font-size: 0.875rem;
  opacity: 0.85;
}
"""

_GEO_JS = """
const requestedOnce = new WeakMap();

export default function (component) {
  const { data, parentElement, setStateValue } = component;
  const btn = parentElement.querySelector("#cp-geo-btn");
  const status = parentElement.querySelector("#cp-geo-status");
  if (!btn || !status) return;

  btn.textContent = (data && data.button_label) || "Refresh location";

  const requestLocation = () => {
    if (!navigator.geolocation) {
      const payload = {
        error: "Geolocation is not supported by this browser.",
        error_code: "UNSUPPORTED",
      };
      status.textContent = payload.error;
      setStateValue("location", payload);
      return;
    }
    if (window.isSecureContext === false) {
      const payload = {
        error: "Geolocation requires HTTPS (or localhost).",
        error_code: "INSECURE_CONTEXT",
      };
      status.textContent = payload.error;
      setStateValue("location", payload);
      return;
    }

    btn.disabled = true;
    status.textContent = "Requesting GPS reading...";

    navigator.geolocation.getCurrentPosition(
      (pos) => {
        btn.disabled = false;
        const payload = {
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracy: pos.coords.accuracy,
          timestamp: pos.timestamp,
          error: null,
          error_code: null,
        };
        status.textContent = `GPS location captured (${payload.latitude.toFixed(5)}, ${payload.longitude.toFixed(5)})`;
        setStateValue("location", payload);
      },
      (err) => {
        btn.disabled = false;
        const codeMap = {
          1: "PERMISSION_DENIED",
          2: "POSITION_UNAVAILABLE",
          3: "TIMEOUT",
        };
        const payload = {
          error: err.message || "Unable to retrieve location.",
          error_code: codeMap[err.code] || "UNKNOWN",
        };
        status.textContent = `GPS error (${payload.error_code}): ${payload.error}`;
        setStateValue("location", payload);
      },
      {
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 0,
      }
    );
  };

  btn.onclick = requestLocation;

  if (data && data.auto_request && !requestedOnce.get(parentElement)) {
    requestedOnce.set(parentElement, true);
    requestLocation();
  }
}
"""

_GEOLOCATION_COMPONENT = st.components.v2.component(
    "campuspass_geolocation",
    html=_GEO_HTML,
    css=_GEO_CSS,
    js=_GEO_JS,
)


def geolocation_widget(
    *,
    key: str = "geo_widget",
    button_label: str = "Refresh location",
    auto_request: bool = False,
    on_location_change: Callable[[], None] | None = None,
) -> dict[str, Any] | None:
    """Render a browser GPS geolocation widget and return the latest reading dict."""
    if on_location_change is None:
        on_location_change = lambda: None

    result = _GEOLOCATION_COMPONENT(
        key=key,
        data={"button_label": button_label, "auto_request": auto_request},
        on_location_change=on_location_change,
    )
    return getattr(result, "location", None)
