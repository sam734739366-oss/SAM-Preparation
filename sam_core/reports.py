"""Read-only report aggregation for attendance, payroll, and dashboards.

All money values remain integer cents.  The service deliberately recalculates the
fixed normal-day/Friday split from actual duration instead of trusting cached
attendance splits, while using the rates captured on each attendance row.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from math import isfinite
from typing import Any, Iterable

from .calculations import ARABIC_DAYS, NORMAL_DAY_MINUTES, calculate_amounts, calculate_breakdown, rate_to_cents
from .errors import ValidationError


_WESTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_REPORT_KINDS = {"all", "regular", "overtime", "financial"}
_PRINT_PAPERS = {"A4", "A5", "Letter"}
_PRINT_ORIENTATIONS = {"Landscape", "Portrait"}
_REPORT_TITLES = {
    "all": "تقرير الحضور والانصراف",
    "regular": "تقرير الساعات العادية",
    "overtime": "تقرير الساعات الإضافي",
    "financial": "التقرير المالي",
}


def _normalized_text_sql(column: str) -> str:
    """SQL expression matching the Western-digit normalization used in Python."""

    expression = column
    for eastern, western in zip("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"):
        expression = f"REPLACE({expression}, '{eastern}', '{western}')"
    return expression


@dataclass
class ReportRow:
    work_date: str
    weekday: str
    employee_id: int
    employee_no: str
    full_name: str
    department: str
    start_time: str
    end_time: str
    duration_minutes: int
    regular_minutes: int
    overtime_minutes: int
    regular_amount_cents: int
    overtime_amount_cents: int
    total_amount_cents: int
    is_friday: bool
    status: str
    notes: str


@dataclass
class ReportTotals:
    duration_minutes: int = 0
    regular_minutes: int = 0
    overtime_minutes: int = 0
    regular_amount_cents: int = 0
    overtime_amount_cents: int = 0
    total_amount_cents: int = 0


@dataclass
class ReportData:
    title: str
    start: date
    end: date
    rows: list[ReportRow]
    totals: ReportTotals
    organization_name: str
    currency: str
    generated_at: str
    print_paper: str = "A4"
    print_orientation: str = "Landscape"
    print_margin_mm: float = 5.0


def western_digits(value: object) -> str:
    """Normalize Arabic/Persian digits at every user-visible report boundary."""

    return str(value if value is not None else "").translate(_WESTERN_DIGITS)


def _as_date(value: date | datetime | str, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(western_digits(value).strip())
        except ValueError as exc:
            raise ValidationError(f"صيغة {field} غير صحيحة") from exc
    raise ValidationError(f"يجب تحديد {field}")


def _non_negative_int(value: object, default: int = 0) -> int:
    if value is None or value == "":
        return default
    try:
        number = int(Decimal(western_digits(value)))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError("قيمة الدقائق أو السعر غير صحيحة") from exc
    return max(0, number)


def _parse_clock(value: object) -> time | None:
    text = western_digits(value).strip()
    if not text or text == "—":
        return None
    try:
        return time.fromisoformat(text)
    except ValueError:
        for pattern in ("%I:%M %p", "%I:%M:%S %p"):
            try:
                return datetime.strptime(text, pattern).time()
            except ValueError:
                pass
    raise ValidationError("صيغة وقت الحضور أو الانصراف غير صحيحة")


def _duration_minutes(attendance: sqlite3.Row) -> int:
    stored = attendance["duration_minutes"]
    if stored is not None:
        return _non_negative_int(stored)
    start = _parse_clock(attendance["start_time"])
    end = _parse_clock(attendance["end_time"])
    if start is None or end is None:
        return 0
    start_minutes = start.hour * 60 + start.minute
    end_minutes = end.hour * 60 + end.minute
    return end_minutes - start_minutes if end_minutes >= start_minutes else 24 * 60 - start_minutes + end_minutes


def _totals(rows: Iterable[ReportRow]) -> ReportTotals:
    result = ReportTotals()
    for row in rows:
        result.duration_minutes += row.duration_minutes
        result.regular_minutes += row.regular_minutes
        result.overtime_minutes += row.overtime_minutes
        result.regular_amount_cents += row.regular_amount_cents
        result.overtime_amount_cents += row.overtime_amount_cents
        result.total_amount_cents += row.total_amount_cents
    return result


class ReportService:
    """Build employee/date reports from the public SQLite connection contract."""

    def __init__(self, db: Any):
        self.db = db

    @staticmethod
    def _settings(conn: sqlite3.Connection) -> dict[str, str]:
        try:
            records = conn.execute("SELECT key, value FROM settings").fetchall()
        except sqlite3.OperationalError:
            records = []
        return {western_digits(row["key"]): western_digits(row["value"]) for row in records}

    @staticmethod
    def _setting(settings: dict[str, str], keys: Iterable[str], default: str = "") -> str:
        for key in keys:
            if key in settings and settings[key] != "":
                return settings[key]
        return default

    @staticmethod
    def _print_settings(settings: dict[str, str]) -> tuple[str, str, float]:
        paper = settings.get("print_paper", "A4")
        orientation = settings.get("print_orientation", "Landscape")
        if paper not in _PRINT_PAPERS:
            paper = "A4"
        if orientation not in _PRINT_ORIENTATIONS:
            orientation = "Landscape"
        try:
            margin = float(settings.get("print_margin_mm", "5"))
        except (TypeError, ValueError, OverflowError):
            margin = 5.0
        if not isfinite(margin) or not 0.01 <= margin <= 50:
            margin = 5.0
        return paper, orientation, margin

    @staticmethod
    def _hire_date(employee: sqlite3.Row) -> date | None:
        value = western_digits(employee["hire_date"]).strip()
        if not value:
            return None
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None

    def _employees(
        self,
        conn: sqlite3.Connection,
        employee_id: int | None,
        department: str | None,
    ) -> list[sqlite3.Row]:
        clauses: list[str] = []
        parameters: list[object] = []
        if employee_id is not None:
            clauses.append("id = ?")
            parameters.append(employee_id)
        if department is not None and western_digits(department).strip():
            clauses.append(f"{_normalized_text_sql('department')} = ?")
            parameters.append(western_digits(department).strip())
        query = """
            SELECT id, employee_no, full_name, department, regular_rate_cents,
                   overtime_rate_cents, hire_date
            FROM employees
        """
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY employee_no COLLATE NOCASE, full_name, id"
        employees = conn.execute(query, parameters).fetchall()
        if employee_id is not None and not employees:
            exists = conn.execute("SELECT 1 FROM employees WHERE id = ?", (employee_id,)).fetchone()
            if exists is None:
                raise ValidationError("الموظف المحدد غير موجود")
        return employees

    def _attendance(
        self,
        conn: sqlite3.Connection,
        employee_ids: list[int],
        start: date,
        end: date,
    ) -> dict[tuple[int, str], sqlite3.Row]:
        if not employee_ids:
            return {}
        placeholders = ",".join("?" for _ in employee_ids)
        query = f"""
            SELECT id, employee_id, work_date, start_time, end_time, period,
                   duration_minutes, regular_minutes, overtime_minutes,
                   regular_rate_cents, overtime_rate_cents,
                   regular_amount_cents, overtime_amount_cents, total_amount_cents, notes
            FROM attendance
            WHERE employee_id IN ({placeholders})
              AND {_normalized_text_sql('work_date')} BETWEEN ? AND ?
            ORDER BY id
        """
        records = conn.execute(query, [*employee_ids, start.isoformat(), end.isoformat()]).fetchall()
        return {(int(row["employee_id"]), western_digits(row["work_date"])[:10]): row for row in records}

    @staticmethod
    def _synthetic_friday_rate(employee: sqlite3.Row, settings: dict[str, str], overtime: bool = False) -> int:
        employee_key = "overtime_rate_cents" if overtime else "regular_rate_cents"
        if employee[employee_key] is not None:
            return _non_negative_int(employee[employee_key])
        cent_keys = (
            ("default_overtime_rate_cents", "overtime_rate_cents")
            if overtime
            else ("default_regular_rate_cents", "regular_rate_cents")
        )
        for key in cent_keys:
            value = ReportService._setting(settings, (key,), "")
            if value != "":
                return _non_negative_int(value)
        # The shared settings page stores default_*_rate as decimal currency
        # units, whereas employee and *_rate_cents values are already cents.
        rate_keys = (
            ("default_overtime_rate", "overtime_rate")
            if overtime
            else ("default_regular_rate", "regular_rate")
        )
        value = ReportService._setting(settings, rate_keys, "")
        return rate_to_cents(value) if value != "" else 0

    @staticmethod
    def _row(
        employee: sqlite3.Row,
        work_date: date,
        attendance: sqlite3.Row | None,
        settings: dict[str, str],
    ) -> ReportRow:
        employee_no = western_digits(employee["employee_no"])
        full_name = western_digits(employee["full_name"])
        department = western_digits(employee["department"])
        is_friday = work_date.weekday() == 4
        if attendance is None:
            if is_friday:
                regular_minutes, overtime_minutes, duration_minutes = NORMAL_DAY_MINUTES, 0, 0
                regular_rate = ReportService._synthetic_friday_rate(employee, settings)
                amounts = calculate_amounts(
                    calculate_breakdown(work_date, duration_minutes), regular_rate, 0
                )
                status = "جمعة تلقائية"
                notes = "8 ساعات عادية تلقائية"
            else:
                duration_minutes = regular_minutes = overtime_minutes = 0
                amounts = calculate_amounts(calculate_breakdown(work_date, 0), 0, 0)
                status = "غياب"
                notes = "لا يوجد سجل حضور"
            start_time = end_time = ""
        else:
            duration_minutes = _duration_minutes(attendance)
            breakdown = calculate_breakdown(work_date, duration_minutes)
            regular_minutes, overtime_minutes = breakdown.regular_minutes, breakdown.overtime_minutes
            # Historical rows use only their captured rates; current employee and
            # setting rates are reserved for synthetic Friday rows.
            regular_rate = _non_negative_int(attendance["regular_rate_cents"])
            overtime_rate = _non_negative_int(attendance["overtime_rate_cents"])
            amounts = calculate_amounts(breakdown, regular_rate, overtime_rate)
            status = "حاضر"
            start_time = western_digits(attendance["start_time"])
            end_time = western_digits(attendance["end_time"])
            notes = western_digits(attendance["notes"])
        return ReportRow(
            work_date=work_date.isoformat(),
            weekday=ARABIC_DAYS[work_date.weekday()],
            employee_id=int(employee["id"]),
            employee_no=employee_no,
            full_name=full_name,
            department=department,
            start_time=start_time,
            end_time=end_time,
            duration_minutes=duration_minutes,
            regular_minutes=regular_minutes,
            overtime_minutes=overtime_minutes,
            regular_amount_cents=amounts.regular_amount_cents,
            overtime_amount_cents=amounts.overtime_amount_cents,
            total_amount_cents=amounts.total_amount_cents,
            is_friday=is_friday,
            status=status,
            notes=notes,
        )

    def build_report(
        self,
        start: date | datetime | str,
        end: date | datetime | str,
        employee_id: int | None = None,
        department: str | None = None,
        kind: str = "all",
    ) -> ReportData:
        start_date = _as_date(start, "تاريخ البداية")
        end_date = _as_date(end, "تاريخ النهاية")
        if end_date < start_date:
            raise ValidationError("تاريخ النهاية يجب ألا يسبق تاريخ البداية")
        kind = western_digits(kind).strip().lower()
        if kind not in _REPORT_KINDS:
            raise ValidationError("نوع التقرير غير صحيح")
        if employee_id is not None:
            try:
                employee_id = int(employee_id)
            except (TypeError, ValueError) as exc:
                raise ValidationError("الموظف المحدد غير صحيح") from exc

        with self.db.connection() as conn:
            settings = self._settings(conn)
            print_paper, print_orientation, print_margin_mm = self._print_settings(settings)
            employees = self._employees(conn, employee_id, department)
            hire_dates = {int(employee["id"]): self._hire_date(employee) for employee in employees}
            attendance = self._attendance(conn, [int(row["id"]) for row in employees], start_date, end_date)
            rows: list[ReportRow] = []
            current = start_date
            while current <= end_date:
                for employee in employees:
                    employee_id = int(employee["id"])
                    record = attendance.get((employee_id, current.isoformat()))
                    hire_date = hire_dates[employee_id]
                    if record is None and hire_date is not None and current < hire_date:
                        continue
                    rows.append(
                        self._row(
                            employee,
                            current,
                            record,
                            settings,
                        )
                    )
                if current == end_date:
                    break
                current += timedelta(days=1)

        if kind == "regular":
            rows = [row for row in rows if row.regular_minutes > 0]
        elif kind == "overtime":
            rows = [row for row in rows if row.overtime_minutes > 0]
        elif kind == "financial":
            rows = [row for row in rows if row.total_amount_cents > 0 or row.is_friday]

        title = _REPORT_TITLES[kind]
        if employee_id is not None and employees:
            title = f"{title} - {western_digits(employees[0]['full_name'])}"
        elif department and western_digits(department).strip():
            title = f"{title} - {western_digits(department).strip()}"
        organization = self._setting(
            settings, ("organization_name", "company_name", "organization"), "SAM Preparation"
        )
        currency = self._setting(settings, ("currency", "currency_name", "currency_symbol"), "ج.م")
        return ReportData(
            title=western_digits(title),
            start=start_date,
            end=end_date,
            rows=rows,
            totals=_totals(rows),
            organization_name=organization,
            currency=currency,
            generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
            print_paper=print_paper,
            print_orientation=print_orientation,
            print_margin_mm=print_margin_mm,
        )

    def dashboard_summary(self, day: date | datetime | str) -> dict[str, Any]:
        report_date = _as_date(day, "تاريخ الملخص")
        report = self.build_report(report_date, report_date)
        with self.db.connection() as conn:
            employee_ids = {
                int(row["id"])
                for row in conn.execute("SELECT id FROM employees").fetchall()
            }
            present_ids = {
                int(row["employee_id"])
                for row in conn.execute(
                    "SELECT DISTINCT employee_id FROM attendance WHERE work_date = ?",
                    (report_date.isoformat(),),
                ).fetchall()
            }
            try:
                recent_records = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 10").fetchall()
            except sqlite3.OperationalError:
                recent_records = []
        rows = [row for row in report.rows if row.employee_id in employee_ids]
        recent = [
            {western_digits(key): western_digits(value) for key, value in dict(row).items()}
            for row in recent_records
        ]
        return {
            "total_employees": len(employee_ids),
            "present_today": len(employee_ids & present_ids),
            "preparation_minutes": sum(row.duration_minutes for row in rows),
            "regular_minutes": sum(row.regular_minutes for row in rows),
            "overtime_minutes": sum(row.overtime_minutes for row in rows),
            "total_amount_cents": sum(row.total_amount_cents for row in rows),
            "recent": recent,
        }

    def financial_summary(
        self,
        start: date | datetime | str,
        end: date | datetime | str,
        department: str | None = None,
    ) -> dict[str, Any]:
        report = self.build_report(start, end, department=department, kind="all")
        grouped: dict[tuple[int, str, str, str], dict[str, Any]] = {}
        for row in report.rows:
            key = (row.employee_id, row.employee_no, row.full_name, row.department)
            if key not in grouped:
                grouped[key] = {
                    "employee_id": row.employee_id,
                    "employee_no": row.employee_no,
                    "full_name": row.full_name,
                    "department": row.department,
                    "attendance_days": 0,
                    "friday_days": 0,
                    "duration_minutes": 0,
                    "regular_minutes": 0,
                    "overtime_minutes": 0,
                    "regular_amount_cents": 0,
                    "overtime_amount_cents": 0,
                    "total_amount_cents": 0,
                }
            item = grouped[key]
            item["attendance_days"] += int(row.status == "حاضر")
            item["friday_days"] += int(row.is_friday)
            for field in (
                "duration_minutes",
                "regular_minutes",
                "overtime_minutes",
                "regular_amount_cents",
                "overtime_amount_cents",
                "total_amount_cents",
            ):
                item[field] += getattr(row, field)
        employee_rows = sorted(
            grouped.values(), key=lambda row: (row["employee_no"], row["full_name"], row["employee_id"])
        )
        departments: dict[str, dict[str, Any]] = {}
        for item in employee_rows:
            name = item["department"]
            if name not in departments:
                departments[name] = {
                    "department": name,
                    "employee_count": 0,
                    "duration_minutes": 0,
                    "regular_minutes": 0,
                    "overtime_minutes": 0,
                    "regular_amount_cents": 0,
                    "overtime_amount_cents": 0,
                    "total_amount_cents": 0,
                }
            department_item = departments[name]
            department_item["employee_count"] += 1
            for field in (
                "duration_minutes",
                "regular_minutes",
                "overtime_minutes",
                "regular_amount_cents",
                "overtime_amount_cents",
                "total_amount_cents",
            ):
                department_item[field] += item[field]
        return {
            "title": "التقرير المالي",
            "start": report.start,
            "end": report.end,
            "organization_name": report.organization_name,
            "currency": report.currency,
            "generated_at": report.generated_at,
            "department": western_digits(department or ""),
            "rows": employee_rows,
            "departments": sorted(departments.values(), key=lambda row: row["department"]),
            "totals": report.totals,
            "total_employees": len(employee_rows),
            "duration_minutes": report.totals.duration_minutes,
            "regular_minutes": report.totals.regular_minutes,
            "overtime_minutes": report.totals.overtime_minutes,
            "regular_amount_cents": report.totals.regular_amount_cents,
            "overtime_amount_cents": report.totals.overtime_amount_cents,
            "total_amount_cents": report.totals.total_amount_cents,
        }
