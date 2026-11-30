from __future__ import annotations

import pytest


@pytest.fixture
def calculations():
    from sam_core import calculations as module

    return module


@pytest.fixture
def database(tmp_path):
    from sam_core.database import Database

    db = Database(tmp_path / "sam_test.db")
    db.initialize()
    return db


@pytest.fixture
def audit(database):
    from sam_core.audit import AuditService

    return AuditService(database)


@pytest.fixture
def users(database, audit):
    from sam_core.users import UserService

    return UserService(database, audit)


@pytest.fixture
def employees(database, audit):
    from sam_core.employees import EmployeeService

    return EmployeeService(database, audit)


@pytest.fixture
def attendance(database, audit):
    from sam_core.attendance import AttendanceService

    return AttendanceService(database, audit)


@pytest.fixture
def admin(users):
    return users.setup_first_admin("مدير النظام", "admin", "StrongPass1!")


@pytest.fixture
def employee_data():
    return {
        "employee_no": "EMP-001",
        "full_name": "أحمد محمد",
        "job_title": "فني إنتاج",
        "department": "الإنتاج",
        "phone": "0501234567",
        "regular_rate": "25.50",
        "overtime_rate": "40.25",
        "hire_date": "2024-01-15",
        "notes": "ملاحظات الموظف",
    }


@pytest.fixture
def core_errors():
    from sam_core import errors

    return errors
