from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from .audit import AuditService
from .calculations import cents_to_rate, rate_to_cents
from .database import Database
from .errors import ConflictError, NotFoundError, ValidationError
from .permissions import require_permission

_EASTERN_DIGITS = frozenset("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")
_DATA_KEYS = frozenset(
    {
        "employee_no",
        "full_name",
        "job_title",
        "department",
        "phone",
        "regular_rate",
        "overtime_rate",
        "hire_date",
        "notes",
    }
)


def _clean_text(value: Any, field: str, *, required: bool = False, max_length: int = 500) -> str:
    if value is None:
        text = ""
    elif isinstance(value, str):
        text = value.strip()
    elif field == "phone" and isinstance(value, int) and not isinstance(value, bool):
        text = str(value)
    else:
        raise ValidationError(f"{field} must be text")
    if any(character in _EASTERN_DIGITS for character in text):
        raise ValidationError(f"{field} must use Western digits only")
    if required and not text:
        raise ValidationError(f"{field} is required")
    if len(text) > max_length:
        raise ValidationError(f"{field} is too long")
    return text


def _parse_hire_date(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        raise ValidationError("hire_date must be a date, not a datetime")
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValidationError("hire_date must be an ISO date")
    text = value.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValidationError("hire_date must be a valid ISO date") from exc


def _employee_dict(row: sqlite3.Row | Mapping[str, Any]) -> dict:
    result = dict(row)
    result["is_active"] = bool(result["is_active"])
    result["regular_rate"] = cents_to_rate(result["regular_rate_cents"])
    result["overtime_rate"] = cents_to_rate(result["overtime_rate_cents"])
    return result


class EmployeeService:
    def __init__(self, db: Database, audit: AuditService):
        self.db = db
        self.audit = audit

    def _prepare_data(self, data: Mapping[str, Any], *, creating: bool) -> dict:
        if not isinstance(data, Mapping):
            raise ValidationError("employee data must be a mapping")
        unknown = set(data) - _DATA_KEYS
        if unknown:
            raise ValidationError(f"unknown employee fields: {', '.join(sorted(map(str, unknown)))}")
        if creating:
            required = ("employee_no", "full_name", "regular_rate", "overtime_rate")
            missing = [key for key in required if key not in data]
            if missing:
                raise ValidationError(f"missing employee fields: {', '.join(missing)}")
        values: dict[str, Any] = {}
        for key, value in data.items():
            if key in {"regular_rate", "overtime_rate"}:
                values[f"{key}_cents"] = rate_to_cents(value)
            elif key == "hire_date":
                values[key] = _parse_hire_date(value)
            else:
                values[key] = _clean_text(
                    value,
                    key,
                    required=key in {"employee_no", "full_name"},
                    max_length=40 if key in {"employee_no", "phone"} else 500,
                )
        if creating:
            values.setdefault("job_title", "")
            values.setdefault("department", "")
            values.setdefault("phone", "")
            values.setdefault("hire_date", None)
            values.setdefault("notes", "")
        return values

    def add_employee(self, data: Mapping[str, Any], actor: Any) -> int:
        require_permission(actor, "employees.create", db=self.db)
        values = self._prepare_data(data, creating=True)
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        try:
            with self.db.connection() as connection:
                cursor = connection.execute(
                    f"INSERT INTO employees ({columns}) VALUES ({placeholders})", tuple(values.values())
                )
                employee_id = int(cursor.lastrowid)
                self.audit._log_in_connection(
                    connection,
                    actor,
                    "employee_add",
                    "employee",
                    employee_id,
                    f"employee_no={values['employee_no']}; full_name={values['full_name']}",
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("employee number already exists") from exc
        return employee_id

    def update_employee(self, id: int, data: Mapping[str, Any], actor: Any) -> None:
        require_permission(actor, "employees.update", db=self.db)
        employee_id = id
        values = self._prepare_data(data, creating=False)
        if not values:
            raise ValidationError("no employee changes supplied")
        try:
            with self.db.connection() as connection:
                existing = connection.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
                if existing is None:
                    raise NotFoundError("employee not found")
                assignments = ", ".join(f"{key} = ?" for key in values)
                connection.execute(
                    f"UPDATE employees SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (*values.values(), employee_id),
                )
                changes = {key: {"old": existing[key], "new": value} for key, value in values.items()}
                self.audit._log_in_connection(
                    connection,
                    actor,
                    "employee_update",
                    "employee",
                    employee_id,
                    json.dumps(changes, ensure_ascii=False, sort_keys=True),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("employee number already exists") from exc

    def set_active(self, id: int, is_active: bool, actor: Any) -> None:
        require_permission(actor, "employees.set_active", db=self.db)
        employee_id = id
        if not isinstance(is_active, bool):
            raise ValidationError("is_active must be a boolean")
        with self.db.connection() as connection:
            existing = connection.execute("SELECT id FROM employees WHERE id = ?", (employee_id,)).fetchone()
            if existing is None:
                raise NotFoundError("employee not found")
            connection.execute(
                "UPDATE employees SET is_active = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (int(is_active), employee_id),
            )
            self.audit._log_in_connection(
                connection,
                actor,
                "employee_set_active",
                "employee",
                employee_id,
                f"is_active={is_active}",
            )

    def delete_employee(self, id: int, actor: Any) -> None:
        require_permission(actor, "employees.delete", db=self.db)
        employee_id = id
        with self.db.connection() as connection:
            existing = connection.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
            if existing is None:
                raise NotFoundError("employee not found")
            has_records = connection.execute(
                "SELECT 1 FROM attendance WHERE employee_id = ? LIMIT 1", (employee_id,)
            ).fetchone()
            if has_records is not None:
                raise ConflictError("employee has attendance records; deactivate instead of deleting")
            connection.execute("DELETE FROM employees WHERE id = ?", (employee_id,))
            self.audit._log_in_connection(
                connection,
                actor,
                "employee_delete",
                "employee",
                employee_id,
                f"employee_no={existing['employee_no']}; full_name={existing['full_name']}",
            )

    def get_employee(self, id: int) -> dict | None:
        employee_id = id
        with self.db.connection() as connection:
            row = connection.execute("SELECT * FROM employees WHERE id = ?", (employee_id,)).fetchone()
        return _employee_dict(row) if row is not None else None

    def list_employees(
        self, search: str = "", department: str = "", include_inactive: bool = True
    ) -> list[dict]:
        if not isinstance(include_inactive, bool):
            raise ValidationError("include_inactive must be a boolean")
        clauses: list[str] = []
        parameters: list[Any] = []
        if not include_inactive:
            clauses.append("is_active = 1")
        search = str(search or "").strip()
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append(
                """(employee_no LIKE ? ESCAPE '\\' OR full_name LIKE ? ESCAPE '\\'
                    OR job_title LIKE ? ESCAPE '\\' OR department LIKE ? ESCAPE '\\'
                    OR phone LIKE ? ESCAPE '\\')"""
            )
            parameters.extend([f"%{escaped}%"] * 5)
        department = str(department or "").strip()
        if department:
            clauses.append("department = ? COLLATE NOCASE")
            parameters.append(department)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.connection() as connection:
            rows = connection.execute(
                f"SELECT * FROM employees {where} ORDER BY employee_no COLLATE NOCASE, id", parameters
            ).fetchall()
        return [_employee_dict(row) for row in rows]
