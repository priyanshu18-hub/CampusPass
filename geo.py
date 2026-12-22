"""GPS validation, Haversine straight-line distance, geofence check, and Folium map."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import folium

from app.auth import require_role
from app.config import settings
from app.db import get_connection


class GeoError(ValueError):
    """Raised on missing, denied, or inaccurate GPS readings."""


EARTH_RADIUS_METERS = 6_371_000.0


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute straight-line Haversine distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_METERS * c


def validate_gps_reading(
    gps_dict: dict[str, Any] | None,
    max_accuracy_meters: float | None = None,
) -> tuple[float, float, float]:
    """Validate a browser GPS reading and return (latitude, longitude, accuracy_meters)."""
    if not gps_dict:
        raise GeoError("GPS reading is missing. Please allow location access and refresh.")
    if gps_dict.get("error"):
        code = gps_dict.get("error_code", "UNKNOWN")
        raise GeoError(f"GPS unavailable ({code}): {gps_dict['error']}")

    try:
        lat = float(gps_dict["latitude"])
        lon = float(gps_dict["longitude"])
        acc = float(gps_dict.get("accuracy", 9999.0))
    except (KeyError, TypeError, ValueError) as exc:
        raise GeoError("Malformed GPS coordinates.") from exc

    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise GeoError("GPS coordinates out of valid range.")

    limit = max_accuracy_meters if max_accuracy_meters is not None else settings.gps_max_accuracy_meters
    if acc > limit:
        raise GeoError(
            f"GPS accuracy too poor (±{acc:.0f} m > {limit:.0f} m). Move near a window or retry."
        )
    return lat, lon, acc


def check_geofence(
    gps_dict: dict[str, Any] | None,
    teacher_lat: float,
    teacher_lon: float,
    radius_meters: float,
    max_accuracy_meters: float | None = None,
) -> dict[str, Any]:
    """Validate GPS and check whether the student is inside the straight-line geofence."""
    lat, lon, acc = validate_gps_reading(gps_dict, max_accuracy_meters=max_accuracy_meters)
    dist = haversine_distance_meters(lat, lon, teacher_lat, teacher_lon)
    return {
        "inside": dist <= radius_meters,
        "distance_meters": dist,
        "radius_meters": radius_meters,
        "accuracy_meters": acc,
        "latitude": lat,
        "longitude": lon,
    }


def record_location_update(
    student_user: dict[str, Any] | None,
    session_id: int,
    gps_dict: dict[str, Any] | None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Record a student's location update only while the attendance session is active."""
    student = require_role(student_user, "student")
    with get_connection(db_path) as conn:
        sess = conn.execute(
            "SELECT * FROM attendance_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if sess is None:
            raise GeoError("Attendance session not found.")
        if sess["status"] != "active":
            raise GeoError("Session has ended; location sharing stopped.")
        if datetime.fromisoformat(sess["expires_at"]) < datetime.now(timezone.utc):
            raise GeoError("Session has expired; location sharing stopped.")

        res = check_geofence(
            gps_dict,
            sess["teacher_lat"],
            sess["teacher_lon"],
            sess["radius_meters"],
        )
        conn.execute(
            """
            INSERT INTO location_updates
                (session_id, student_profile_id, latitude, longitude, accuracy_meters, distance_meters, inside_geofence)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                student["profile_id"],
                res["latitude"],
                res["longitude"],
                res["accuracy_meters"],
                res["distance_meters"],
                1 if res["inside"] else 0,
            ),
        )
    return res


def build_geofence_map(
    teacher_lat: float,
    teacher_lon: float,
    radius_meters: float,
    student_locations: list[dict[str, Any]] | None = None,
) -> folium.Map:
    """Build a Folium map showing teacher location, geofence circle, and students."""
    m = folium.Map(location=[teacher_lat, teacher_lon], zoom_start=17)
    folium.Circle(
        location=[teacher_lat, teacher_lon],
        radius=radius_meters,
        color="#2563eb",
        fill=True,
        fill_opacity=0.15,
        popup=f"Geofence ({radius_meters:.0f} m straight-line)",
    ).add_to(m)
    folium.Marker(
        location=[teacher_lat, teacher_lon],
        popup="Teacher",
        icon=folium.Icon(color="blue", icon="user"),
    ).add_to(m)

    for loc in student_locations or []:
        inside = bool(loc.get("inside_geofence"))
        color = "green" if inside else "red"
        label = loc.get("full_name", f"Student {loc.get('student_profile_id', '')}")
        dist = loc.get("distance_meters", 0.0)
        folium.Marker(
            location=[loc["latitude"], loc["longitude"]],
            popup=f"{label} ({dist:.1f} m)",
            icon=folium.Icon(color=color, icon="info-sign"),
        ).add_to(m)
    return m
