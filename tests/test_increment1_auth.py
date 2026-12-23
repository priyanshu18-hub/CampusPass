"""Increment 1 tests: database schema, auth, registration, and role guards."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.auth import (
    AuthError,
    AuthorizationError,
    login_user,
    register_student,
    register_teacher,
    require_role,
    verify_session_token,
)
from app.db import init_db


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_campuspass.db"
    init_db(db_file)
    return db_file


def test_register_and_login_both_roles(temp_db: Path) -> None:
    s = register_student("alice@example.com", "Alice", "secret123", "STU001", db_path=temp_db)
    t = register_teacher("bob@example.com", "Bob", "secret456", "TCH001", db_path=temp_db)

    assert s["role"] == "student"
    assert t["role"] == "teacher"

    s_login = login_user("alice@example.com", "secret123", db_path=temp_db)
    assert s_login["user"]["student_id"] == "STU001"
    payload = verify_session_token(s_login["token"])
    assert payload["role"] == "student"

    t_login = login_user("bob@example.com", "secret456", db_path=temp_db)
    assert t_login["user"]["teacher_id"] == "TCH001"


def test_wrong_password_rejected(temp_db: Path) -> None:
    register_student("alice@example.com", "Alice", "secret123", "STU001", db_path=temp_db)
    with pytest.raises(AuthError, match="Invalid email or password"):
        login_user("alice@example.com", "wrongpass", db_path=temp_db)


def test_duplicate_email_and_ids_rejected(temp_db: Path) -> None:
    register_student("alice@example.com", "Alice", "secret123", "STU001", db_path=temp_db)
    with pytest.raises(AuthError, match="email"):
        register_student("alice@example.com", "Alice 2", "secret123", "STU002", db_path=temp_db)
    with pytest.raises(AuthError, match="Student ID"):
        register_student("alice2@example.com", "Alice 2", "secret123", "STU001", db_path=temp_db)

    register_teacher("bob@example.com", "Bob", "secret456", "TCH001", db_path=temp_db)
    with pytest.raises(AuthError, match="Teacher ID"):
        register_teacher("bob2@example.com", "Bob 2", "secret456", "TCH001", db_path=temp_db)


def test_role_guard_blocks_cross_role_access(temp_db: Path) -> None:
    s = register_student("alice@example.com", "Alice", "secret123", "STU001", db_path=temp_db)
    t = register_teacher("bob@example.com", "Bob", "secret456", "TCH001", db_path=temp_db)

    require_role(s, "student")
    require_role(t, "teacher")

    with pytest.raises(AuthorizationError):
        require_role(s, "teacher")
    with pytest.raises(AuthorizationError):
        require_role(t, "student")
    with pytest.raises(AuthorizationError):
        require_role(None, "student")
