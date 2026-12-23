"""Increment 0 tests: /health page and core dependency smoke checks."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_health_page_renders_without_exception() -> None:
    """Verify the /health page runs and all automated backend/AI checks pass."""
    app_path = Path(__file__).resolve().parent.parent / "streamlit_app.py"
    at = AppTest.from_file(app_path, default_timeout=30).run()
    at.switch_page("app_pages/health.py").run()
    assert not at.exception
    success_msgs = [el.value for el in at.success]
    assert any("Database:" in m for m in success_msgs), f"Missing DB PASS: {success_msgs}"
    assert any("Fernet encryption" in m for m in success_msgs), f"Missing Fernet PASS: {success_msgs}"
    assert any("TOTP" in m for m in success_msgs), f"Missing TOTP PASS: {success_msgs}"
    assert any("Face:" in m for m in success_msgs), f"Missing Face PASS: {success_msgs}"
    assert any("Voice:" in m for m in success_msgs), f"Missing Voice PASS: {success_msgs}"


def test_https_cert_generated() -> None:
    """Verify self-signed TLS certificate and key exist."""
    cert_dir = Path(__file__).resolve().parent.parent / "certs"
    assert (cert_dir / "cert.pem").exists()
    assert (cert_dir / "key.pem").exists()
