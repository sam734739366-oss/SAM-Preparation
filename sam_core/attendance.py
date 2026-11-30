from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

from .audit import AuditService
from .calculations import (
    ARABIC_DAYS,
    calculate_amounts,
    calculate_breakdown,
    cents_to_rate,
    minutes_between,
)
from .database import Database
from .errors import ConflictError, NotFoundError, ValidationError
from .permissions import require_permission

_DATA_KEYS = frozenset({"employee_id", "work_date", "start_time", "end_time", "period", "notes"})
_EASTERN_DIGITS = frozenset("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")
_RECORD_SELECT = """
    SELECT a.*, e.employee_no, e.full_name, e.job_title, e.department, e.phone,
           e.is_active AS employee_active
    FROM attendance AS a
    JOIN employees AS e ON e.id = a.employee_id
"""


def _employee_id(value: Any) -> int:
    if isinstance(value, bool):
        raise ValidationError("employee_id must be a positive integer")
    if isinstance(value, int):
        result = value
    elif isinstance(value, str) and value.strip().isdigit() and not any(c in _EASTERN_DIGITS for c in value):
        result = int(value.strip())
    else:
        raise ValidationError("employee_id must be a positive integer")
    if result <= 0:
        raise ValidationError("employee_id must be a positive integer")
    return result


def _work_date(value: Any) -> date:
    if isinstance(value, datetime):
        raise ValidationError("work_date must be a date, not a datetime")
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        raise ValidationError("work_date must be a date or ISO date string")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValidationError("work_date must be a valid ISO date") from exc


def _clock_time(value: Any) -> time:
    if isinstance(value, datetime):
        raise ValidationError("time must not include a date")
    if isinstance(value, time):
        result = value
    elif isinstance(value, str):
        text = value.strip()
        if any(character in _EASTERN_DIGITS for character in text):
            raise ValidationError("times must use Western digits only")
        try:
            result = time.fromisoformat(text)
        except ValueError:
            try:
                result = datetime.strptime(text.upper(), "%I:%M %p").time()
            except ValueError as exc:
                raise ValidationError("time must be a valid ISO or 12-hour time") from exc
    else:
        raise ValidationError("time must be a datetime.time or time string")
    if result.tzinfo is not None or result.second or result.microsecond:
        raise ValidationError("time must be a local whole-minute value")
    return result.replace(tzinfo=None)


def _period(value: Any) -> str:
    if not isinstance(value, str):
        raise ValidationError("period is required")
    normalized = value.strip().casefold()
    mapping = {
        "صباحاً": "صباحاً",
        "صباحا": "صباحاً",
        "صباح": "صباحاً",
        "ص": "صباحاً",
        "am": "صباحاً",
        "morning": "صباحاً",
        "مساءً": "مساءً",
        "مساء": "مساءً",
        "م": "مساءً",
        "pm": "مساءً",
        "evening": "مساءً",
    }
    if normalized not in mapping:
        raise ValidationError("period must be morning or evening")
    return mapping[normalized]


def _notes(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError("notes must be text")
    text = value.strip()
    if len(text) > 2000:
        raise ValidationError("notes are too long")
    if any(character in _EASTERN_DIGITS for character in text):
        raise ValidationError("notes must use Western digits only")
    return text


def _record_dict(row: sqlite3.Row | Mapping[str, Any]) -> dict:
    result = dict(row)
    work_date = _work_date(result["work_date"])
    result["day_name"] = ARABIC_DAYS[work_date.weekday()]
    result["is_friday"] = work_date.weekday() == 4
    result["has_attendance"] = True
    result["attendance_id"] = result["id"]
    result["employee_active"] = bool(result["employee_active"])
    result["regular_rate"] = cents_to_rate(result["regular_rate_cents"])
    result["overtime_rate"] = cents_to_rate(result["overtime_rate_cents"])
    return result


class AttendanceService:
    def __init__(self, db: Database, audit: AuditService):
        self.db = db
        self.audit = audit

    def _normalize_data(self, data: Mapping[str, Any], existing: Mapping[str, Any] | None = None) -> dict:
        if not isinstance(data, Mapping):
            raise ValidationError("attendance data must be a mapping")
        unknown = set(data) - _DATA_KEYS
        if unknown:
            raise ValidationError(f"unknown attendance fields: {', '.join(sorted(map(str, unknown)))}")
        merged = dict(existing or {})
        merged.update(data)
        required = ("employee_id", "work_date", "start_time", "end_time", "period")
        missing = [key for key in required if key not in merged or merged[key] is None or merged[key] == ""]
        if missing:
            raise ValidationError(f"missing attendance fields: {', '.join(missing)}")
        start = _clock_time(merged["start_time"])
        end = _clock_time(merged["end_time"])
        duration = minutes_between(start, end)
        if duration <= 0:
            raise ValidationError("attendance duration must be greater than zero")
        return {
            "employee_id": _employee_id(merged["employee_id"]),
            "work_date": _work_date(merged["work_date"]),
            "start_time": start,
            "end_time": end,
            "period": _period(merged["period"]),
            "notes": _notes(merged.get("notes", "")),
            "duration_minutes": duration,
        }

    @staticmethod
    def _calculate(employee: Mapping[str, Any], values: Mapping[str, Any]) -> dict:
        breakdown = calculate_breakdown(values["work_date"], values["duration_minutes"])
        regular_rate = int(employee["regular_rate_cents"])
        overtime_rate = int(employee["overtime_rate_cents"])
        amounts = calculate_amounts(breakdown, regular_rate, overtime_rate)
        return {
            **values,
            "regular_minutes": breakdown.regular_minutes,
            "overtime_minutes": breakdown.overtime_minutes,
            "total_minutes": breakdown.total_minutes,
            "regular_rate_cents": regular_rate,
            "overtime_rate_cents": overtime_rate,
            "regular_amount_cents": amounts.regular_amount_cents,
            "overtime_amount_cents": amounts.overtime_amount_cents,
            "total_amount_cents": amounts.total_amount_cents,
        }

    @staticmethod
    def _preview_dict(values: Mapping[str, Any]) -> dict:
        work_date = values["work_date"]
        return {
            "employee_id": values["employee_id"],
            "work_date": work_date.isoformat(),
            "day_name": ARABIC_DAYS[work_date.weekday()],
            "start_time": values["start_time"].strftime("%H:%M"),
            "end_time": values["end_time"].strftime("%H:%M"),
            "period": values["period"],
            "notes": values["notes"],
            "duration_minutes": values["duration_minutes"],
            "regular_minutes": values["regular_minutes"],
            "overtime_minutes": values["overtime_minutes"],
            "total_minutes": values["total_minutes"],
            "regular_rate_cents": values["regular_rate_cents"],
            "overtime_rate_cents": values["overtime_rate_cents"],
            "regular_rate": cents_to_rate(values["regular_rate_cents"]),
            "overtime_rate": cents_to_rate(values["overtime_rate_cents"]),
            "regular_amount_cents": values["regular_amount_cents"],
            "overtime_amount_cents": values["overtime_amount_cents"],
            "total_amount_cents": values["total_amount_cents"],
        }

    def preview(self, data: Mapping[str, Any]) -> dict:
        normalized = self._normalize_data(data)
        with self.db.connection() as connection:
            employee = connection.execute(
                "SELECT * FROM employees WHERE id = ?", (normalized["employee_id"],)
            ).fetchone()
        if employee is None:
            raise NotFoundError("employee not found")
        return self._preview_dict(self._calculate(employee, normalized))

    def save_attendance(self, data: Mapping[str, Any], actor: Any) -> int:
        require_permission(actor, "attendance.create", db=self.db)
        normalized = self._normalize_data(data)
        try:
            with self.db.connection() as connection:
                employee = connection.execute(
                    "SELECT * FROM employees WHERE id = ?", (normalized["employee_id"],)
                ).fetchone()
                if employee is None:
                    raise NotFoundError("employee not found")
                values = self._calculate(employee, normalized)
                cursor = connection.execute(
                    """
                    INSERT INTO attendance (
                        employee_id, work_date, start_time, end_time, period, notes,
                        duration_minutes, regular_minutes, overtime_minutes, total_minutes,
                        regular_rate_cents, overtime_rate_cents,
                        regular_amount_cents, overtime_amount_cents, total_amount_cents
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        values["employee_id"],
                        values["work_date"].isoformat(),
                        values["start_time"].strftime("%H:%M"),
                        values["end_time"].strftime("%H:%M"),
                        values["period"],
                        values["notes"],
                        values["duration_minutes"],
                        values["regular_minutes"],
                        values["overtime_minutes"],
                        values["total_minutes"],
                        values["regular_rate_cents"],
                        values["overtime_rate_cents"],
                        values["regular_amount_cents"],
                        values["overtime_amount_cents"],
                        values["total_amount_cents"],
                    ),
                )
                record_id = int(cursor.lastrowid)
                self.audit._log_in_connection(
                    connection,
                    actor,
                    "attendance_add",
                    "attendance",
                    record_id,
                    json.dumps(
                        {
                            "employee_id": values["employee_id"],
                            "work_date": values["work_date"].isoformat(),
                            "duration_minutes": values["duration_minutes"],
                            "total_amount_cents": values["total_amount_cents"],
                        },
                        ensure_ascii=False,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("attendance already exists for this employee and date") from exc
        return record_id

    def update_attendance(self, id: int, data: Mapping[str, Any], actor: Any) -> None:
        require_permission(actor, "attendance.update", db=self.db)
        record_id = id
        if not isinstance(data, Mapping):
            raise ValidationError("attendance data must be a mapping")
        if not data:
            raise ValidationError("no attendance changes supplied")
        try:
            with self.db.connection() as connection:
                existing = connection.execute("SELECT * FROM attendance WHERE id = ?", (record_id,)).fetchone()
                if existing is None:
                    raise NotFoundError("attendance record not found")
                normalized = self._normalize_data(data, existing)
                if normalized["employee_id"] != existing["employee_id"]:
                    employee = connection.execute(
                        "SELECT * FROM employees WHERE id = ?", (normalized["employee_id"],)
                    ).fetchone()
                    if employee is None:
                        raise NotFoundError("employee not found")
                    values = self._calculate(employee, normalized)
                else:
                    values = self._calculate(existing, normalized)
                connection.execute(
                    """
                    UPDATE attendance SET
                        employee_id = ?, work_date = ?, start_time = ?, end_time = ?, period = ?, notes = ?,
                        duration_minutes = ?, regular_minutes = ?, overtime_minutes = ?, total_minutes = ?,
                        regular_rate_cents = ?, overtime_rate_cents = ?,
                        regular_amount_cents = ?, overtime_amount_cents = ?, total_amount_cents = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        values["employee_id"],
                        values["work_date"].isoformat(),
                        values["start_time"].strftime("%H:%M"),
                        values["end_time"].strftime("%H:%M"),
                        values["period"],
                        values["notes"],
                        values["duration_minutes"],
                        values["regular_minutes"],
                        values["overtime_minutes"],
                        values["total_minutes"],
                        values["regular_rate_cents"],
                        values["overtime_rate_cents"],
                        values["regular_amount_cents"],
                        values["overtime_amount_cents"],
                        values["total_amount_cents"],
                        record_id,
                    ),
                )
                self.audit._log_in_connection(
                    connection,
                    actor,
                    "attendance_update",
                    "attendance",
                    record_id,
                    json.dumps(
                        {
                            "changed_fields": sorted(map(str, data)),
                            "work_date": values["work_date"].isoformat(),
                            "duration_minutes": values["duration_minutes"],
                            "total_amount_cents": values["total_amount_cents"],
                        },
                        ensure_ascii=False,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("attendance already exists for this employee and date") from exc

    def delete_attendance(self, id: int, actor: Any) -> None:
        require_permission(actor, "attendance.delete", db=self.db)
        record_id = id
        with self.db.connection() as connection:
            existing = connection.execute("SELECT * FROM attendance WHERE id = ?", (record_id,)).fetchone()
            if existing is None:
                raise NotFoundError("attendance record not found")
            connection.execute("DELETE FROM attendance WHERE id = ?", (record_id,))
            self.audit._log_in_connection(
                connection,
                actor,
                "attendance_delete",
                "attendance",
                record_id,
                f"employee_id={existing['employee_id']}; work_date={existing['work_date']}",
            )

    def get_record(self, id: int) -> dict | None:
        record_id = id
        with self.db.connection() as connection:
            row = connection.execute(f"{_RECORD_SELECT} WHERE a.id = ?", (record_id,)).fetchone()
        return _record_dict(row) if row is not None else None

    def list_records(
        self,
        employee_id: int | None = None,
        start: date | str | None = None,
        end: date | str | None = None,
        search: str = "",
    ) -> list[dict]:
        clauses: list[str] = []
        parameters: list[Any] = []
        if employee_id is not None:
            clauses.append("a.employee_id = ?")
            parameters.append(_employee_id(employee_id))
        if start is not None:
            clauses.append("a.work_date >= ?")
            parameters.append(_work_date(start).isoformat())
        if end is not None:
            clauses.append("a.work_date <= ?")
            parameters.append(_work_date(end).isoformat())
        if start is not None and end is not None and _work_date(start) > _work_date(end):
            raise ValidationError("start date cannot be after end date")
        search = str(search or "").strip()
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append(
                """(e.employee_no LIKE ? ESCAPE '\\' OR e.full_name LIKE ? ESCAPE '\\'
                    OR e.department LIKE ? ESCAPE '\\' OR a.notes LIKE ? ESCAPE '\\'
                    OR a.work_date LIKE ? ESCAPE '\\')"""
            )
            parameters.extend([f"%{escaped}%"] * 5)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.connection() as connection:
            rows = connection.execute(
                f"{_RECORD_SELECT} {where} ORDER BY a.work_date DESC, a.id DESC", parameters
            ).fetchall()
        return [_record_dict(row) for row in rows]

    def report_rows(
        self,
        start: date | str,
        end: date | str,
        employee_id: int | None = None,
        search: str = "",
        include_inactive: bool = True,
    ) -> list[dict]:
        """Return actual rows and eligible missing Fridays on or after hire date.

        Attended rows retain their historical rate/amount snapshots. A missing
        Friday uses the employee's current rates because no attendance rate was
        ever snapshotted for that date.
        """

        start_date = _work_date(start)
        end_date = _work_date(end)
        if start_date > end_date:
            raise ValidationError("start date cannot be after end date")
        if not isinstance(include_inactive, bool):
            raise ValidationError("include_inactive must be a boolean")
        clauses: list[str] = []
        parameters: list[Any] = []
        if not include_inactive:
            clauses.append("is_active = 1")
        if employee_id is not None:
            clauses.append("id = ?")
            parameters.append(_employee_id(employee_id))
        search = str(search or "").strip()
        if search:
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            clauses.append(
                """(employee_no LIKE ? ESCAPE '\\' OR full_name LIKE ? ESCAPE '\\'
                    OR department LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\')"""
            )
            parameters.extend([f"%{escaped}%"] * 4)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.db.connection() as connection:
            employees = connection.execute(
                f"SELECT * FROM employees {where} ORDER BY full_name COLLATE NOCASE, id", parameters
            ).fetchall()
            if not employees:
                return []
            ids = [int(employee["id"]) for employee in employees]
            placeholders = ", ".join("?" for _ in ids)
            records = connection.execute(
                f"""
                {_RECORD_SELECT}
                WHERE a.work_date BETWEEN ? AND ? AND a.employee_id IN ({placeholders})
                ORDER BY a.work_date, a.employee_id, a.id
                """,
                (start_date.isoformat(), end_date.isoformat(), *ids),
            ).fetchall()
        by_employee_date = {(int(row["employee_id"]), row["work_date"]): row for row in records}
        hire_dates = {
            int(employee["id"]): date.fromisoformat(employee["hire_date"])
            if employee["hire_date"]
            else None
            for employee in employees
        }
        result: list[dict] = []
        current_date = start_date
        while current_date <= end_date:
            for employee in employees:
                key = (int(employee["id"]), current_date.isoformat())
                row = by_employee_date.get(key)
                if row is not None:
                    result.append(_record_dict(row))
                elif current_date.weekday() == 4:
                    hire_date = hire_dates[int(employee["id"])]
                    if hire_date is not None and current_date < hire_date:
                        continue
                    values = self._calculate(
                        employee,
                        {
                            "employee_id": int(employee["id"]),
                            "work_date": current_date,
                            "start_time": time(0, 0),
                            "end_time": time(0, 0),
                            "period": "",
                            "notes": "",
                            "duration_minutes": 0,
                        },
                    )
                    synthetic = {
                        "id": None,
                        "attendance_id": None,
                        "employee_id": int(employee["id"]),
                        "employee_no": employee["employee_no"],
                        "full_name": employee["full_name"],
                        "job_title": employee["job_title"],
                        "department": employee["department"],
                        "phone": employee["phone"],
                        "employee_active": bool(employee["is_active"]),
                        "work_date": current_date.isoformat(),
                        "day_name": ARABIC_DAYS[current_date.weekday()],
                        "is_friday": True,
                        "has_attendance": False,
                        "start_time": None,
                        "end_time": None,
                        "period": "",
                        "notes": "",
                        "duration_minutes": 0,
                        "regular_minutes": values["regular_minutes"],
                        "overtime_minutes": values["overtime_minutes"],
                        "total_minutes": values["total_minutes"],
                        "regular_rate_cents": values["regular_rate_cents"],
                        "overtime_rate_cents": values["overtime_rate_cents"],
                        "regular_rate": cents_to_rate(values["regular_rate_cents"]),
                        "overtime_rate": cents_to_rate(values["overtime_rate_cents"]),
                        "regular_amount_cents": values["regular_amount_cents"],
                        "overtime_amount_cents": values["overtime_amount_cents"],
                        "total_amount_cents": values["total_amount_cents"],
                    }
                    result.append(synthetic)
            if current_date == end_date:
                break
            current_date += timedelta(days=1)
        return result
