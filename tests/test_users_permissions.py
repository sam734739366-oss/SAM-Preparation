from __future__ import annotations

from datetime import date

import pytest


def test_login_success_wrong_password_and_inactive_user_are_audited(
    users, audit, admin, core_errors
):
    assert users.authenticate("admin", "StrongPass1!").id == admin.id
    assert users.authenticate("ADMIN", "StrongPass1!").id == admin.id
    assert users.authenticate("admin", "wrong-password") is None
    assert users.authenticate("missing", "StrongPass1!") is None

    user_id = users.create_user(
        {
            "full_name": "مستخدم عادي",
            "username": "regular",
            "password": "RegularPass9!",
            "role": "user",
        },
        admin,
    )
    users.set_active(id=user_id, is_active=False, actor=admin)
    assert users.authenticate("regular", "RegularPass9!") is None
    actions = {entry["action"] for entry in audit.list_logs()}
    assert "login_success" in actions
    assert "login_failed" in actions


def test_first_admin_requires_explicit_setup_and_passwords_are_salted(
    users, database, core_errors
):
    assert users.count_users() == 0
    assert users.authenticate("admin", "Admin@12345") is None
    with pytest.raises(core_errors.ValidationError):
        users.setup_first_admin("مدير", "admin", "short")
    assert users.count_users() == 0

    first = users.setup_first_admin("مدير النظام", "admin", "ChosenPass9!")
    assert (first.username, first.full_name, first.role, first.is_active) == (
        "admin",
        "مدير النظام",
        "admin",
        True,
    )
    with pytest.raises(core_errors.ConflictError):
        users.setup_first_admin("مدير آخر", "other", "OtherPass9!")

    second_id = users.create_user(
        {
            "full_name": "مستخدم ثانٍ",
            "username": "second",
            "password": "ChosenPass9!",
            "role": "manager",
        },
        first,
    )
    with database.connection() as connection:
        hashes = connection.execute(
            "SELECT password_hash FROM users WHERE id IN (?, ?) ORDER BY id", (first.id, second_id)
        ).fetchall()
    assert len(hashes) == 2
    assert all(row[0].startswith("pbkdf2_sha256$") for row in hashes)
    assert all("ChosenPass9!" not in row[0] for row in hashes)
    assert hashes[0][0] != hashes[1][0]
    assert "password_hash" not in users.get_user(first.id)



def test_role_permissions_are_enforced_by_services(
    users, employees, attendance, admin, employee_data, core_errors
):
    from sam_core.permissions import ROLE_PERMISSIONS, has_permission

    assert {"employees", "attendance", "reports", "backup", "settings"} <= ROLE_PERMISSIONS["manager"]
    assert {"employees", "attendance", "reports", "backup", "settings"} <= ROLE_PERMISSIONS["admin"]
    assert {"attendance", "reports"} <= ROLE_PERMISSIONS["user"]
    assert "reports" in ROLE_PERMISSIONS["viewer"]

    manager = users.create_user(
        {"full_name": "مسؤول", "username": "manager", "password": "ManagerPass9!", "role": "manager"},
        admin,
    )
    regular = users.create_user(
        {"full_name": "مستخدم", "username": "user", "password": "UserPass9!", "role": "user"},
        admin,
    )
    viewer = users.create_user(
        {"full_name": "مشاهد", "username": "viewer", "password": "ViewerPass9!", "role": "viewer"},
        admin,
    )
    manager = users.get_user(manager)
    regular = users.get_user(regular)
    viewer = users.get_user(viewer)

    assert has_permission("admin", "employees.delete") is True
    assert has_permission("admin", "users.manage") is True
    assert has_permission("manager", "employees") is True
    assert has_permission("manager", "attendance") is True
    assert has_permission("manager", "reports") is True
    assert has_permission("manager", "backup") is True
    assert has_permission("manager", "settings") is True
    assert has_permission("manager", "employees.delete") is False
    assert has_permission("manager", "users.manage") is False
    assert has_permission("user", "attendance") is True
    assert has_permission("user", "reports") is True
    assert has_permission("user", "employees.update") is False
    assert has_permission("viewer", "reports") is True
    assert has_permission("viewer", "attendance") is False

    employee_id = employees.add_employee(employee_data, admin)
    employees.set_active(employee_id, False, manager)
    employees.set_active(employee_id, True, manager)
    with pytest.raises(core_errors.PermissionDenied):
        employees.delete_employee(employee_id, manager)
    with pytest.raises(core_errors.PermissionDenied):
        users.create_user(
            {"full_name": "ممنوع", "username": "forbidden", "password": "Forbidden9!", "role": "user"},
            manager,
        )
    with pytest.raises(core_errors.PermissionDenied):
        attendance.save_attendance(
            {
                "employee_id": employee_id,
                "work_date": date(2025, 1, 6),
                "start_time": "08:00",
                "end_time": "16:00",
                "period": "صباحاً",
                "notes": "",
            },
            viewer,
        )
    assert employees.get_employee(employee_id)["is_active"] is True


def test_ui_permission_aliases_preserve_granular_and_admin_only_permissions():
    from sam_core.permissions import ROLE_PERMISSIONS, has_permission

    aliases = {
        "dashboard.view",
        "employees.manage",
        "attendance.edit",
        "records.view",
        "financial_reports.view",
        "permissions.view",
        "about.view",
        "backup.manage",
        "settings.manage",
    }
    manager_aliases = aliases - {"permissions.view"}
    user_aliases = {"dashboard.view", "attendance.edit", "records.view", "about.view"}
    viewer_aliases = {"reports", "financial_reports.view", "about.view"}

    assert aliases <= ROLE_PERMISSIONS["admin"]
    assert manager_aliases <= ROLE_PERMISSIONS["manager"]
    assert user_aliases <= ROLE_PERMISSIONS["user"]
    assert viewer_aliases <= ROLE_PERMISSIONS["viewer"]
    assert {"employees.create", "employees.update", "attendance.create", "backup.create", "settings.update"} <= ROLE_PERMISSIONS["manager"]
    assert {"attendance.create", "attendance.update", "attendance.delete", "reports.view", "reports.financial"} <= ROLE_PERMISSIONS["user"]
    assert has_permission("manager", "backup.manage") is True
    assert has_permission("manager", "settings.manage") is True
    assert has_permission("user", "records.view") is True
    assert all(not has_permission(role, "employees.delete") for role in ("manager", "user", "viewer"))
    assert all(not has_permission(role, "users.manage") for role in ("manager", "user", "viewer"))


def test_all_core_mutations_login_and_logout_are_audited(
    users, employees, attendance, audit, admin, employee_data
):
    employee_id = employees.add_employee(data=employee_data, actor=admin)
    employees.update_employee(id=employee_id, data={"regular_rate": "30.00"}, actor=admin)
    employees.set_active(id=employee_id, is_active=False, actor=admin)
    employees.set_active(id=employee_id, is_active=True, actor=admin)
    record_id = attendance.save_attendance(
        {
            "employee_id": employee_id,
            "work_date": date(2025, 1, 6),
            "start_time": "08:00",
            "end_time": "16:00",
            "period": "صباحاً",
            "notes": "قبل التعديل",
        },
        admin,
    )
    attendance.update_attendance(id=record_id, data={"notes": "بعد التعديل"}, actor=admin)
    attendance.delete_attendance(id=record_id, actor=admin)
    employees.delete_employee(id=employee_id, actor=admin)

    manager_id = users.create_user(
        {"full_name": "مسؤول", "username": "manager", "password": "ManagerPass9!", "role": "manager"},
        admin,
    )
    users.update_user(id=manager_id, data={"full_name": "مسؤول محدث"}, actor=admin)
    users.set_password(id=manager_id, new_password="NewManagerPass9!", actor=admin)
    users.set_active(id=manager_id, is_active=False, actor=admin)
    users.set_active(id=manager_id, is_active=True, actor=admin)
    manager = users.authenticate(username="manager", password="NewManagerPass9!")
    users.logout(actor=manager)

    logs = audit.list_logs(limit=1000)
    actions = {entry["action"] for entry in logs}
    expected = {
        "admin_setup",
        "employee_add",
        "employee_update",
        "employee_set_active",
        "employee_delete",
        "attendance_add",
        "attendance_update",
        "attendance_delete",
        "user_create",
        "user_update",
        "user_password_change",
        "user_set_active",
        "login_success",
        "logout",
    }
    assert expected <= actions
    rate_logs = audit.list_logs(search="regular_rate")
    assert rate_logs
    assert rate_logs[0]["actor"] == "admin"
    assert all(entry["timestamp"] for entry in logs)
    assert users.authenticate("manager", "ManagerPass9!") is None


@pytest.mark.parametrize("database_change", ["role", "inactive"])
@pytest.mark.parametrize("operation", ["employee", "attendance", "user", "backup"])
def test_services_reload_stale_actor_before_authorizing(
    users, employees, attendance, database, admin, employee_data, tmp_path, core_errors,
    database_change, operation,
):
    employee_id = employees.add_employee(employee_data, admin)
    with database.connection() as connection:
        if database_change == "role":
            connection.execute("UPDATE users SET role = 'viewer' WHERE id = ?", (admin.id,))
        else:
            connection.execute("UPDATE users SET is_active = 0 WHERE id = ?", (admin.id,))

    stale_actor = {
        "id": admin.id,
        "username": admin.username,
        "full_name": admin.full_name,
        "role": "admin",
        "is_active": True,
    }
    with pytest.raises(core_errors.PermissionDenied):
        if operation == "employee":
            employees.update_employee(employee_id, {"full_name": "تغيير ممنوع"}, stale_actor)
        elif operation == "attendance":
            attendance.save_attendance(
                {
                    "employee_id": employee_id,
                    "work_date": date(2025, 1, 6),
                    "start_time": "08:00",
                    "end_time": "16:00",
                    "period": "صباحاً",
                    "notes": "",
                },
                stale_actor,
            )
        elif operation == "user":
            users.create_user(
                {
                    "full_name": "مستخدم ممنوع",
                    "username": "forbidden",
                    "password": "Forbidden9!",
                    "role": "user",
                },
                stale_actor,
            )
        else:
            from sam_core.backup import BackupService

            BackupService(database, tmp_path / "backups").create_backup(stale_actor)


@pytest.mark.parametrize("changes", [{"role": "manager"}, {"is_active": False}])
def test_update_user_cannot_remove_final_active_admin(users, admin, core_errors, changes):
    with pytest.raises(core_errors.ConflictError):
        users.update_user(admin.id, changes, admin)

    current = users.get_user(admin.id)
    assert current["role"] == "admin"
    assert current["is_active"] is True


def test_set_active_cannot_deactivate_final_active_admin(users, admin, core_errors):
    with pytest.raises(core_errors.ConflictError):
        users.set_active(admin.id, False, admin)

    assert users.get_user(admin.id)["is_active"] is True


def test_persian_digits_are_rejected_in_user_validation(users, admin, core_errors):
    with pytest.raises(core_errors.ValidationError):
        users.create_user(
            {
                "full_name": "مستخدم",
                "username": "user۱۲۳",
                "password": "UserPass9!",
                "role": "user",
            },
            admin,
        )

    assert [user["username"] for user in users.list_users()] == ["admin"]
