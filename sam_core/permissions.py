from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .errors import PermissionDenied

ROLES = ("admin", "manager", "user", "viewer")

_EMPLOYEE_PERMISSIONS = {
    "employees.view",
    "employees.create",
    "employees.update",
    "employees.set_active",
}
_ATTENDANCE_PERMISSIONS = {
    "attendance.view",
    "attendance.create",
    "attendance.update",
    "attendance.delete",
}
_REPORT_PERMISSIONS = {"reports.view", "reports.financial"}
_BACKUP_PERMISSIONS = {"backup.create", "backup.restore", "backup.verify", "backup.list"}
_SETTINGS_PERMISSIONS = {"settings.view", "settings.update"}
_UI_PERMISSIONS = {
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
_ALL_PERMISSIONS = (
    _EMPLOYEE_PERMISSIONS
    | _ATTENDANCE_PERMISSIONS
    | _REPORT_PERMISSIONS
    | _BACKUP_PERMISSIONS
    | _SETTINGS_PERMISSIONS
    | _UI_PERMISSIONS
    | {"employees.delete", "users.manage", "audit.view"}
    | {"employees", "attendance", "reports", "backup", "settings", "users", "audit"}
)

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": set(_ALL_PERMISSIONS),
    "manager": set(
        _EMPLOYEE_PERMISSIONS
        | _ATTENDANCE_PERMISSIONS
        | _REPORT_PERMISSIONS
        | _BACKUP_PERMISSIONS
        | _SETTINGS_PERMISSIONS
        | (_UI_PERMISSIONS - {"permissions.view"})
        | {"employees", "attendance", "reports", "backup", "settings", "audit.view"}
    ),
    "user": set(_EMPLOYEE_PERMISSIONS & {"employees.view"})
    | _ATTENDANCE_PERMISSIONS
    | _REPORT_PERMISSIONS
    | {"attendance", "reports", "dashboard.view", "attendance.edit", "records.view", "about.view"},
    "viewer": set(_REPORT_PERMISSIONS) | {"reports", "financial_reports.view", "about.view"},
}


def has_permission(role: str, permission: str) -> bool:
    """Check a granular permission or a module name such as ``attendance``."""

    if role == "admin":
        return True
    granted = ROLE_PERMISSIONS.get(role, set())
    if permission in granted:
        return True
    if "." not in permission:
        prefix = f"{permission}."
        return any(item.startswith(prefix) for item in granted)
    return False


def actor_role(actor: Any) -> str:
    if isinstance(actor, Mapping):
        role = actor.get("role")
        active = actor.get("is_active", True)
    else:
        role = getattr(actor, "role", None)
        active = getattr(actor, "is_active", True)
    if not isinstance(role, str) or role not in ROLES:
        raise PermissionDenied("a valid user role is required")
    if not active:
        raise PermissionDenied("inactive users cannot perform this operation")
    return role


def require_permission(actor: Any, permission: str, db: Any = None) -> None:
    """Authorize an actor, reloading DB-backed users when a database is supplied."""

    if db is not None:
        if isinstance(actor, Mapping):
            actor_id = actor.get("id")
        else:
            actor_id = getattr(actor, "id", None)
        if actor_id is not None:
            with db.connection() as connection:
                row = connection.execute(
                    "SELECT role, is_active FROM users WHERE id = ?", (actor_id,)
                ).fetchone()
            if row is None:
                raise PermissionDenied("user no longer exists")
            actor = {"role": row[0], "is_active": bool(row[1])}
    if not has_permission(actor_role(actor), permission):
        raise PermissionDenied(f"permission required: {permission}")
