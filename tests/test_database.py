from __future__ import annotations

import sqlite3
from datetime import date

import pytest


def test_database_integrity_and_required_sqlite_pragmas(database):
    from sam_core import config

    assert config.APP_NAME == "SAM Preparation"
    assert config.APP_VERSION == "1.0.0"
    assert config.resource_path(rel="icons/app.png") == config.RESOURCE_DIR / "icons" / "app.png"
    assert config.DB_PATH.parent == config.data_dir() / "database"
    assert config.BACKUP_DIR == config.data_dir() / "backups"
    assert config.EXPORT_DIR == config.data_dir() / "exports"
    assert config.LOG_DIR == config.data_dir() / "logs"
    assert database.integrity_check() is True
    with database.connection() as connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] >= 5000
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO attendance (
                    employee_id, work_date, start_time, end_time, period, notes,
                    duration_minutes, regular_minutes, overtime_minutes, total_minutes,
                    regular_rate_cents, overtime_rate_cents,
                    regular_amount_cents, overtime_amount_cents, total_amount_cents
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (999999, "2025-01-06", "08:00", "16:00", "صباحاً", "", 480, 480, 0, 480, 2500, 4000, 20000, 0, 20000),
            )
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")
    assert database.integrity_check() is True


def test_setting_survives_database_reopen(tmp_path):
    from sam_core.database import Database

    database = Database(tmp_path / "settings.db")
    database.initialize()
    with database.connection() as connection:
        connection.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)",
            ("ui.theme", "dark"),
        )

    reopened = Database(database.path)
    reopened.initialize()
    with reopened.connection() as connection:
        row = connection.execute(
            "SELECT key, value FROM settings WHERE key = ?", ("ui.theme",)
        ).fetchone()

    assert row is not None
    assert (row["key"], row["value"]) == ("ui.theme", "dark")


def test_employee_attendance_and_user_survive_database_reopen(
    database, employees, attendance, admin, employee_data, tmp_path
):
    employee_id = employees.add_employee(employee_data, admin)
    record_id = attendance.save_attendance(
        {
            "employee_id": employee_id,
            "work_date": date(2025, 1, 6),
            "start_time": "08:00",
            "end_time": "16:00",
            "period": "صباحاً",
            "notes": "وردية عادية",
        },
        admin,
    )

    reopened = type(database)(tmp_path / "sam_test.db")
    reopened.initialize()
    assert reopened.integrity_check() is True
    from sam_core.audit import AuditService
    from sam_core.attendance import AttendanceService
    from sam_core.employees import EmployeeService

    reopened_employees = EmployeeService(reopened, AuditService(reopened))
    reopened_attendance = AttendanceService(reopened, AuditService(reopened))
    assert reopened_employees.get_employee(id=employee_id)["full_name"] == "أحمد محمد"
    assert reopened_attendance.get_record(id=record_id)["duration_minutes"] == 480
    assert reopened.integrity_check() is True


def test_arabic_text_day_names_and_notes_round_trip(
    calculations, employees, attendance, admin, employee_data
):
    assert calculations.ARABIC_DAYS[4] == "الجمعة"
    employee_id = employees.add_employee(employee_data, admin)
    record_id = attendance.save_attendance(
        {
            "employee_id": employee_id,
            "work_date": date(2025, 1, 3),
            "start_time": "22:00",
            "end_time": "01:00",
            "period": "مساءً",
            "notes": "تحضير إضافي يوم الجمعة",
        },
        admin,
    )
    employee = employees.get_employee(employee_id)
    record = attendance.get_record(record_id)
    assert employee["full_name"] == "أحمد محمد"
    assert employee["department"] == "الإنتاج"
    assert record["notes"] == "تحضير إضافي يوم الجمعة"
    assert record["day_name"] == "الجمعة"
    assert record["period"] == "مساءً"


def test_eastern_arabic_digits_are_rejected_and_western_digits_are_preserved(
    employees, admin, employee_data, core_errors
):
    invalid = dict(employee_data, employee_no="EMP-١٢٣", phone="٠٥٠١٢٣٤٥٦٧")
    with pytest.raises(core_errors.ValidationError):
        employees.add_employee(invalid, admin)
    assert employees.list_employees() == []

    valid = dict(employee_data, employee_no="EMP-123", phone="0501234567")
    employee_id = employees.add_employee(valid, admin)
    employee = employees.get_employee(employee_id)
    assert employee["employee_no"] == "EMP-123"
    assert employee["phone"] == "0501234567"
    rendered = f"{employee['employee_no']} {employee['phone']} {employee['id']}"
    assert not any(digit in rendered for digit in "٠١٢٣٤٥٦٧٨٩")

    second_data = dict(valid, employee_no="EMP-124", full_name="موظف ثانٍ")
    second_id = employees.add_employee(second_data, admin)
    with pytest.raises(core_errors.ConflictError):
        employees.add_employee(dict(valid, full_name="موظف مكرر"), admin)
    with pytest.raises(core_errors.ConflictError):
        employees.update_employee(second_id, {"employee_no": "EMP-123"}, admin)
    assert employees.get_employee(second_id)["employee_no"] == "EMP-124"


@pytest.mark.parametrize("starting_version", [0, 1])
def test_initialize_additively_migrates_legacy_database_to_version_2(tmp_path, starting_version):
    from sam_core.database import Database

    path = tmp_path / f"legacy_v{starting_version}.db"
    connection = sqlite3.connect(str(path))
    try:
        connection.execute(
            """
            CREATE TABLE employees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_no TEXT NOT NULL UNIQUE COLLATE NOCASE,
                full_name TEXT NOT NULL,
                job_title TEXT NOT NULL DEFAULT '',
                department TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                regular_rate_cents INTEGER NOT NULL,
                overtime_rate_cents INTEGER NOT NULL,
                hire_date TEXT,
                notes TEXT NOT NULL DEFAULT '',
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            "INSERT INTO employees (employee_no, full_name, regular_rate_cents, overtime_rate_cents) "
            "VALUES ('LEGACY-1', 'موظف محفوظ', 2500, 4000)"
        )
        connection.execute(f"PRAGMA user_version={starting_version}")
        connection.commit()
    finally:
        connection.close()

    database = Database(path)
    database.initialize()

    with database.connection() as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        employee = connection.execute("SELECT full_name FROM employees WHERE id = 1").fetchone()
        settings = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'settings'"
        ).fetchone()

    assert version == 2
    assert employee is not None and employee["full_name"] == "موظف محفوظ"
    assert settings is not None


def test_initialize_rejects_newer_schema_without_changing_data(tmp_path):
    from sam_core.database import Database

    path = tmp_path / "future.db"
    connection = sqlite3.connect(str(path))
    try:
        connection.execute("CREATE TABLE preserved (value TEXT NOT NULL)")
        connection.execute("INSERT INTO preserved (value) VALUES ('keep me')")
        connection.execute("PRAGMA user_version=3")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(sqlite3.DatabaseError):
        Database(path).initialize()

    connection = sqlite3.connect(str(path))
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 3
        assert connection.execute("SELECT value FROM preserved").fetchone()[0] == "keep me"
    finally:
        connection.close()


@pytest.mark.parametrize("changes", [{"phone": "۰۱۲۳۴۵۶۷۸۹"}, {"regular_rate": "۲۵.۵"}])
def test_persian_digits_are_rejected_in_employee_validation(
    employees, admin, employee_data, core_errors, changes
):
    with pytest.raises(core_errors.ValidationError):
        employees.add_employee(dict(employee_data, **changes), admin)

    assert employees.list_employees() == []
