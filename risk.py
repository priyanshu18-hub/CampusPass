"""Explainable proxy-risk scoring engine with configurable weights."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RiskWeights:
    shared_device: int = 50
    near_geofence_limit: int = 20
    poor_gps_accuracy: int = 15
    clustered_location: int = 25


DEFAULT_WEIGHTS = RiskWeights()


def classify_risk(score: int) -> str:
    """Classify numeric risk score into LOW, MEDIUM, HIGH, or REVIEW."""
    if score >= 50:
        return "REVIEW"
    if score >= 30:
        return "HIGH"
    if score >= 15:
        return "MEDIUM"
    return "LOW"


def evaluate_risk(
    *,
    shared_device: bool = False,
    distance_meters: float = 0.0,
    radius_meters: float = 100.0,
    accuracy_meters: float = 10.0,
    clustered_location: bool = False,
    weights: RiskWeights = DEFAULT_WEIGHTS,
) -> dict[str, Any]:
    """Compute explainable risk score, level, and individual human-readable reasons."""
    score = 0
    reasons: list[str] = []

    if shared_device:
        score += weights.shared_device
        reasons.append(f"Shared device detected (+{weights.shared_device})")
    if radius_meters > 0 and distance_meters >= 0.85 * radius_meters:
        score += weights.near_geofence_limit
        reasons.append(
            f"Near geofence boundary: {distance_meters:.1f}m / {radius_meters:.0f}m (+{weights.near_geofence_limit})"
        )
    if accuracy_meters > 50.0:
        score += weights.poor_gps_accuracy
        reasons.append(f"Low GPS accuracy: ±{accuracy_meters:.0f}m (+{weights.poor_gps_accuracy})")
    if clustered_location:
        score += weights.clustered_location
        reasons.append(f"Identical/clustered GPS with another student (+{weights.clustered_location})")

    level = classify_risk(score)
    return {"score": score, "level": level, "reasons": reasons}
