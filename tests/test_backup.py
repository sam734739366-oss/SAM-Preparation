from __future__ import annotations

from datetime import date
import sqlite3

import pytest


def test_backup_verify_restore_and_pre_restore_backup(database, audit, employees, attendance, admin, tmp_path, core_errors):
    from sam_core.backup import BackupService

    backup_dir = tmp_path / "backups"
    service = BackupService(database, backup_dir)
    employee_id = employees.add_employee(
        {
            "employee_no": "EMP-BACKUP",
            "full_name": "موظف النسخ",
            "job_title": "فني",
            "department": "الصيانة",
            "phone": "0500000000",
            "regular_rate": "30.00",
            "overtime_rate": "45.00",
            "hire_date": "2024-01-01",
            "notes": "الأصل",
        },
        admin,
    )
    attendance.save_attendance(
        {
            "employee_id": employee_id,
            "work_date": date(2025, 1, 3),
            "start_time": "08:00",
            "end_time": "11:00",
            "period": "صباحاً",
            "notes": "سجل أصلي",
        },
        admin,
    )

    backup_path = service.create_backup(admin, label="manual")
    assert backup_path.startswith(str(backup_dir))
    assert backup_path.endswith(".db")
    assert "manual" in backup_path
    assert service.verify_backup(backup_path) is True
    assert any(item["path"] == backup_path for item in service.list_backups())
    assert "backup_create" in {entry["action"] for entry in audit.list_logs()}

    employees.update_employee(employee_id, {"full_name": "موظف معدل", "notes": "قبل الاستعادة"}, admin)
    extra_id = employees.add_employee(
        {
            "employee_no": "EMP-EXTRA",
            "full_name": "موظف مؤقت",
            "job_title": "عامل",
            "department": "الإنتاج",
            "phone": "0511111111",
            "regular_rate": "20.00",
            "overtime_rate": "30.00",
            "hire_date": "2025-01-01",
            "notes": "",
        },
        admin,
    )
    result = service.restore_backup(path=backup_path, actor=admin)
    assert result == str(database.path)
    assert employees.get_employee(employee_id)["full_name"] == "موظف النسخ"
    assert employees.get_employee(extra_id) is None
    assert len(attendance.list_records(employee_id=employee_id)) == 1
    assert database.integrity_check() is True

    backups = service.list_backups()
    assert len(backups) >= 2
    pre_restore = next(item for item in backups if item["path"] != backup_path)
    assert service.verify_backup(pre_restore["path"]) is True
    from sam_core.database import Database

    restored_pre_state = Database(pre_restore["path"])
    from sam_core.audit import AuditService
    from sam_core.employees import EmployeeService

    pre_employees = EmployeeService(restored_pre_state, AuditService(restored_pre_state))
    assert pre_employees.get_employee(employee_id)["full_name"] == "موظف معدل"
    assert pre_employees.get_employee(extra_id) is not None

    corrupt = tmp_path / "corrupt.db"
    corrupt.write_bytes(b"this is not a sqlite database")
    assert service.verify_backup(str(corrupt)) is False
    with pytest.raises(core_errors.ValidationError):
        service.restore_backup(str(corrupt), admin)
    assert employees.get_employee(employee_id)["full_name"] == "موظف النسخ"
    actions = {entry["action"] for entry in audit.list_logs()}
    assert "backup_restore" in actions


@pytest.mark.parametrize("schema_kind", ["empty", "unrelated", "employees_only"])
def test_verify_backup_rejects_databases_without_complete_sam_schema(
    database, tmp_path, schema_kind
):
    from sam_core.backup import BackupService

    candidate = tmp_path / f"{schema_kind}.db"
    connection = sqlite3.connect(str(candidate))
    try:
        if schema_kind == "unrelated":
            connection.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
        elif schema_kind == "employees_only":
            connection.execute("CREATE TABLE employees (id INTEGER PRIMARY KEY)")
            connection.execute("PRAGMA user_version=2")
        connection.commit()
    finally:
        connection.close()

    service = BackupService(database, tmp_path / "backups")
    assert service.verify_backup(candidate) is False


def test_verify_backup_rejects_unsupported_schema_version(database, admin, tmp_path):
    from sam_core.backup import BackupService

    service = BackupService(database, tmp_path / "backups")
    candidate = service.create_backup(admin)
    connection = sqlite3.connect(candidate)
    try:
        connection.execute("PRAGMA user_version=99")
        connection.commit()
    finally:
        connection.close()

    assert service.verify_backup(candidate) is False


def test_restore_backup_preserves_data_with_live_connection_open(
    database, employees, admin, employee_data, tmp_path
):
    from sam_core.backup import BackupService

    employee_id = employees.add_employee(employee_data, admin)
    service = BackupService(database, tmp_path / "backups")
    backup_path = service.create_backup(admin)
    employees.update_employee(employee_id, {"full_name": "اسم معدل"}, admin)

    held_connection = sqlite3.connect(str(database.path))
    try:
        assert held_connection.execute(
            "SELECT full_name FROM employees WHERE id = ?", (employee_id,)
        ).fetchone()[0] == "اسم معدل"
        try:
            result = service.restore_backup(backup_path, admin)
        except OSError as exc:
            pytest.fail(f"restore must update SQLite in place rather than replace its file: {exc}")
        assert result == str(database.path)
        assert held_connection.execute(
            "SELECT full_name FROM employees WHERE id = ?", (employee_id,)
        ).fetchone()[0] == employee_data["full_name"]
    finally:
        held_connection.close()


def test_persian_digits_are_rejected_in_backup_labels(database, admin, tmp_path, core_errors):
    from sam_core.backup import BackupService

    service = BackupService(database, tmp_path / "backups")
    with pytest.raises(core_errors.ValidationError):
        service.create_backup(admin, label="نسخه۱۲۳")

    assert service.list_backups() == []
