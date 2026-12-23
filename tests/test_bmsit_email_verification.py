"""Tests for @bmsit.in student email restriction and OTP verification."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.auth import (
    AuthError,
    login_user,
    register_student,
    register_teacher,
    verify_student_email,
)
from app.db import init_db


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_bmsit_email.db"
    init_db(db_file)
    return db_file


@pytest.mark.parametrize(
    "bad_email",
    [
        "student@gmail.com",
        "student@yahoo.com",
        "student@outlook.com",
        "student@bmsit.edu.in",
    ],
)
def test_non_bmsit_student_emails_rejected(temp_db: Path, bad_email: str) -> None:
    with pytest.raises(AuthError, match="@bmsit.in"):
        register_student(bad_email, "Student", "pass123", "STU01", db_path=temp_db)


def test_bmsit_student_requires_otp_verification_before_login(temp_db: Path) -> None:
    res = register_student("Student@BMSIT.IN", "Student", "pass123", "STU01", db_path=temp_db)
    assert res["email"] == "student@bmsit.in"
    assert res["email_verified"] is False

    # Login blocked before OTP verification
    with pytest.raises(AuthError, match="verify your @bmsit.in email"):
        login_user("student@bmsit.in", "pass123", db_path=temp_db)

    # Wrong OTP rejected
    with pytest.raises(AuthError, match="Invalid"):
        verify_student_email("student@bmsit.in", "000000", db_path=temp_db)

    # Correct OTP verifies and allows login
    verify_student_email("student@bmsit.in", res["verification_otp"], db_path=temp_db)
    login_res = login_user("student@bmsit.in", "pass123", db_path=temp_db)
    assert login_res["user"]["email"] == "student@bmsit.in"


def test_teacher_registration_unrestricted(temp_db: Path) -> None:
    t = register_teacher("prof@gmail.com", "Prof", "pass123", "TCH01", db_path=temp_db)
    assert t["role"] == "teacher"
    login_res = login_user("prof@gmail.com", "pass123", db_path=temp_db)
    assert login_res["user"]["email"] == "prof@gmail.com"
