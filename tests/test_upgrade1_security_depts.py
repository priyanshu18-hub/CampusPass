"""Upgrade 1 tests: 4 roles, login lockout, password reset, departments, notifications."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.auth import (
    AuthError,
    AuthorizationError,
    login_user,
    register_admin,
    register_student,
    require_role,
    reset_password,
)
from app.db import init_db
from app.departments import create_department, list_departments
from app.notifications import create_notification, list_notifications, mark_notifications_read


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_upgrade1.db"
    init_db(db_file)
    return db_file


def test_login_lockout_and_password_reset(temp_db: Path) -> None:
    register_student("s1@example.com", "Stu One", "pass123", "S001", db_path=temp_db)
    for _ in range(5):
        with pytest.raises(AuthError, match="Invalid email or password"):
            login_user("s1@example.com", "wrong", db_path=temp_db)

    with pytest.raises(AuthError, match="temporarily locked"):
        login_user("s1@example.com", "pass123", db_path=temp_db)

    reset_password("s1@example.com", "newpass123", db_path=temp_db)
    res = login_user("s1@example.com", "newpass123", db_path=temp_db)
    assert res["user"]["email"] == "s1@example.com"


def test_four_roles_departments_and_notifications(temp_db: Path) -> None:
    sys_admin = register_admin("sys@example.com", "Sys Admin", "pass123", "sys_admin", db_path=temp_db)
    dept_admin = register_admin("dept@example.com", "Dept Admin", "pass123", "dept_admin", db_path=temp_db)

    require_role(sys_admin, ("sys_admin", "dept_admin"))
    with pytest.raises(AuthorizationError):
        create_department(dept_admin, "Computer Science", "CSE", db_path=temp_db)

    dept = create_department(sys_admin, "Computer Science", "CSE", db_path=temp_db)
    assert dept["code"] == "CSE"
    assert len(list_departments(db_path=temp_db)) == 1

    create_notification(dept_admin["profile_id"], "Welcome", "Department ready", db_path=temp_db)
    notes = list_notifications(dept_admin["profile_id"], unread_only=True, db_path=temp_db)
    assert len(notes) == 1
    mark_notifications_read(dept_admin["profile_id"], db_path=temp_db)
    assert len(list_notifications(dept_admin["profile_id"], unread_only=True, db_path=temp_db)) == 0
