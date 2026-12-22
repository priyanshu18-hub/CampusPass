"""Application configuration loader for CampusPass."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")


@dataclass(frozen=True)
class Settings:
    """Typed application settings loaded from environment variables."""

    base_dir: Path = BASE_DIR
    database_url: str = os.getenv("DATABASE_URL", "").strip()
    sqlite_path: Path = BASE_DIR / "data" / "campuspass.db"
    app_secret_key: str = os.getenv("APP_SECRET_KEY", "dev-insecure-secret-change-me")
    fernet_key: str = os.getenv("FERNET_KEY", "").strip()
    face_match_threshold: float = float(os.getenv("FACE_MATCH_THRESHOLD", "0.65"))
    voice_match_threshold: float = float(os.getenv("VOICE_MATCH_THRESHOLD", "0.45"))
    gps_max_accuracy_meters: float = float(os.getenv("GPS_MAX_ACCURACY_METERS", "150.0"))
    default_geofence_radius_meters: float = float(
        os.getenv("DEFAULT_GEOFENCE_RADIUS_METERS", "5.0")
    )
    risk_review_threshold: int = int(os.getenv("RISK_REVIEW_THRESHOLD", "50"))
    model_cache_dir: Path = BASE_DIR / os.getenv("MODEL_CACHE_DIR", "models")
    smtp_host: str = os.getenv("SMTP_HOST", "").strip()
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "").strip()
    smtp_password: str = os.getenv("SMTP_PASSWORD", "").strip()
    smtp_from: str = os.getenv("SMTP_FROM", "").strip()

    def get_fernet(self) -> Fernet:
        """Return a Fernet instance using FERNET_KEY or a deterministic dev key."""
        if self.fernet_key:
            return Fernet(self.fernet_key.encode("utf-8"))
        # Deterministic dev-only fallback derived from app_secret_key (32 urlsafe base64 bytes)
        import base64
        import hashlib

        digest = hashlib.sha256(self.app_secret_key.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))


settings = Settings()
