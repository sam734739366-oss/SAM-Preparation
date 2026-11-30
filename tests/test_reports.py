from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest

from sam_core.reports import ReportService


class TemporaryDatabase:
    """Small real-SQLite adapter with the public Database.connection() contract."""

    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self):
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def add_attendance(
    db: TemporaryDatabase,
    *,
    employee_id: int,
    work_date: str,
    start_time: str = "08:00",
    end_time: str = "16:00",
    period: str = "صباحاً",
    duration_minutes: int | None,
    regular_minutes: int | None,
    overtime_minutes: int | None,
    regular_rate_cents: int | None,
    overtime_rate_cents: int | None,
    regular_amount_cents: int | None = None,
    overtime_amount_cents: int | None = None,
    total_amount_cents: int | None = None,
    notes: str = "سجل اختبار",
) -> None:
    with db.connection() as conn:
        conn.execute(
            """
            INSERT INTO attendance (
                employee_id, work_date, start_time, end_time, period,
                duration_minutes, regular_minutes, overtime_minutes,
                regular_rate_cents, overtime_rate_cents,
                regular_amount_cents, overtime_amount_cents, total_amount_cents, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                employee_id,
                work_date,
                start_time,
                end_time,
                period,
                duration_minutes,
                regular_minutes,
                overtime_minutes,
                regular_rate_cents,
                overtime_rate_cents,
                regular_amount_cents,
                overtime_amount_cents,
                total_amount_cents,
                notes,
            ),
        )


@pytest.fixture
def db(tmp_path: Path) -> TemporaryDatabase:
    path = tmp_path / "reports-test.sqlite"
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE employees (
            id INTEGER PRIMARY KEY,
            employee_no TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            job_title TEXT NOT NULL DEFAULT '',
            department TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            regular_rate_cents INTEGER,
            overtime_rate_cents INTEGER,
            hire_date TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            notes TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL REFERENCES employees(id),
            work_date TEXT NOT NULL,
            start_time TEXT,
            end_time TEXT,
            period TEXT,
            duration_minutes INTEGER,
            regular_minutes INTEGER,
            overtime_minutes INTEGER,
            regular_rate_cents INTEGER,
            overtime_rate_cents INTEGER,
            regular_amount_cents INTEGER,
            overtime_amount_cents INTEGER,
            total_amount_cents INTEGER,
            notes TEXT NOT NULL DEFAULT '',
            UNIQUE(employee_id, work_date)
        );
        CREATE TABLE settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.executemany(
        """
        INSERT INTO employees (
            id, employee_no, full_name, job_title, department, phone,
            regular_rate_cents, overtime_rate_cents, hire_date, is_active, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, "E001", "أحمد علي", "فني", "الإنتاج", "0100", 6000, 9000, "2026-01-01", 1, ""),
            (2, "E002", "سارة محمد", "محاسبة", "الإدارة", "0200", 3000, 4500, "2026-01-01", 1, ""),
        ],
    )
    conn.executemany(
        "INSERT INTO settings(key, value) VALUES (?, ?)",
        [
            ("organization_name", "شركة الاختبار"),
            ("currency", "ج.م"),
            ("regular_rate_cents", "2000"),
            ("overtime_rate_cents", "3000"),
        ],
    )
    conn.executemany(
        """
        INSERT INTO attendance (
            employee_id, work_date, start_time, end_time, period,
            duration_minutes, regular_minutes, overtime_minutes,
            regular_rate_cents, overtime_rate_cents,
            regular_amount_cents, overtime_amount_cents, total_amount_cents, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (1, "2026-06-01", "08:00", "14:00", "صباحاً", 360, 360, 0, 6000, 9000, 36000, 0, 36000, "6 ساعات"),
            (1, "2026-06-02", "08:00", "16:00", "صباحاً", 480, 480, 0, 6000, 9000, 48000, 0, 48000, "8 ساعات"),
            (1, "2026-06-03", "08:00", "18:00", "صباحاً", 600, 480, 120, 6000, 9000, 48000, 18000, 66000, "10 ساعات"),
            # Deliberately stale split values: reporting must enforce the Friday rule.
            (1, "2026-06-05", "08:00", "11:00", "صباحاً", 180, 180, 0, 7000, 10000, None, None, None, "جمعة 3 ساعات"),
        ],
    )
    conn.execute(
        """
        INSERT INTO audit_logs(user_id, action, details, created_at)
        VALUES (1, 'تسجيل حضور', 'أحمد علي', '2026-06-05 12:00:00')
        """
    )
    conn.commit()
    conn.close()
    return TemporaryDatabase(path)


@pytest.mark.parametrize(
    ("work_date", "weekday", "duration", "regular", "overtime", "regular_amount", "overtime_amount"),
    [
        ("2026-06-01", "الاثنين", 360, 360, 0, 36000, 0),
        ("2026-06-02", "الثلاثاء", 480, 480, 0, 48000, 0),
        ("2026-06-03", "الأربعاء", 600, 480, 120, 48000, 18000),
    ],
)
def test_normal_day_split_and_payroll(
    db, work_date, weekday, duration, regular, overtime, regular_amount, overtime_amount
):
    report = ReportService(db).build_report(date.fromisoformat(work_date), date.fromisoformat(work_date), employee_id=1)

    assert len(report.rows) == 1
    row = report.rows[0]
    assert row.status == "حاضر"
    assert row.is_friday is False
    assert row.weekday == weekday
    assert (row.duration_minutes, row.regular_minutes, row.overtime_minutes) == (duration, regular, overtime)
    assert (row.regular_amount_cents, row.overtime_amount_cents) == (regular_amount, overtime_amount)
    assert row.total_amount_cents == regular_amount + overtime_amount


def test_friday_absent_is_automatic_eight_regular_hours(db):
    report = ReportService(db).build_report(date(2026, 6, 12), date(2026, 6, 12), employee_id=1)

    assert len(report.rows) == 1
    row = report.rows[0]
    assert row.status == "جمعة تلقائية"
    assert row.is_friday is True
    assert row.weekday == "الجمعة"
    assert row.duration_minutes == 0
    assert (row.regular_minutes, row.overtime_minutes) == (480, 0)
    assert (row.regular_amount_cents, row.overtime_amount_cents, row.total_amount_cents) == (48000, 0, 48000)
    assert (row.start_time, row.end_time) == ("", "")


@pytest.mark.parametrize(
    ("work_date", "employee_id", "duration", "regular", "overtime", "total"),
    [
        ("2026-06-05", 1, 180, 480, 180, 86000),
        ("2026-06-19", 2, 600, 480, 600, 69000),
    ],
)
def test_attended_friday_adds_all_actual_minutes_as_overtime(
    db, work_date, employee_id, duration, regular, overtime, total
):
    if work_date == "2026-06-19":
        add_attendance(
            db,
            employee_id=2,
            work_date=work_date,
            start_time="08:00",
            end_time="18:00",
            duration_minutes=600,
            regular_minutes=0,
            overtime_minutes=600,
            regular_rate_cents=3000,
            overtime_rate_cents=4500,
        )
    report = ReportService(db).build_report(
        date.fromisoformat(work_date), date.fromisoformat(work_date), employee_id=employee_id
    )

    row = report.rows[0]
    assert row.status == "حاضر"
    assert row.is_friday is True
    assert (row.duration_minutes, row.regular_minutes, row.overtime_minutes) == (duration, regular, overtime)
    assert row.total_amount_cents == total


def test_every_friday_appears_for_every_selected_employee(db):
    report = ReportService(db).build_report(date(2026, 5, 29), date(2026, 6, 12))

    fridays = [row for row in report.rows if row.is_friday]
    assert sorted((row.employee_id, row.work_date) for row in fridays) == [
        (1, "2026-05-29"),
        (1, "2026-06-05"),
        (1, "2026-06-12"),
        (2, "2026-05-29"),
        (2, "2026-06-05"),
        (2, "2026-06-12"),
    ]
    automatic = [row for row in fridays if row.status == "جمعة تلقائية"]
    assert len(automatic) == 5
    assert all(row.regular_minutes == 480 and row.overtime_minutes == 0 for row in automatic)
    assert all(row.work_date and row.weekday == "الجمعة" for row in fridays)


def test_skips_absent_rows_before_hire_date_but_keeps_actual_attendance(db):
    with db.connection() as conn:
        conn.execute("UPDATE employees SET hire_date = '2026-06-03' WHERE id = 1")

    report = ReportService(db).build_report(date(2026, 5, 29), date(2026, 6, 5), employee_id=1)

    # May 29 is an absent Friday before hiring; June 1-2 are anomalous actual rows.
    assert [row.work_date for row in report.rows] == [
        "2026-06-01",
        "2026-06-02",
        "2026-06-03",
        "2026-06-04",
        "2026-06-05",
    ]
    assert [row.status for row in report.rows[:2]] == ["حاضر", "حاضر"]
    assert report.rows[3].status == "غياب"


def test_report_at_date_max_does_not_overflow(db):
    report = ReportService(db).build_report(date.max, date.max, employee_id=1)

    assert len(report.rows) == 1
    assert report.rows[0].work_date == "9999-12-31"
    assert report.rows[0].is_friday is True
    assert report.rows[0].status == "جمعة تلقائية"


def test_every_date_is_represented_with_absence_status(db):
    report = ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 3), employee_id=2)

    assert [row.work_date for row in report.rows] == ["2026-06-01", "2026-06-02", "2026-06-03"]
    assert all(row.status == "غياب" for row in report.rows)
    assert all(row.duration_minutes == row.regular_minutes == row.overtime_minutes == 0 for row in report.rows)


def test_attendance_rates_are_snapshots_and_synthetic_friday_uses_current_rate(db):
    attended = ReportService(db).build_report(date(2026, 6, 5), date(2026, 6, 5), employee_id=1)
    synthetic = ReportService(db).build_report(date(2026, 6, 12), date(2026, 6, 12), employee_id=1)

    assert attended.rows[0].regular_amount_cents == 56000
    assert attended.rows[0].overtime_amount_cents == 30000
    assert synthetic.rows[0].regular_amount_cents == 48000


def test_synthetic_friday_converts_decimal_default_setting_rates_to_cents(db):
    with db.connection() as conn:
        conn.execute("UPDATE employees SET regular_rate_cents = NULL WHERE id = 1")
        conn.execute("DELETE FROM settings WHERE key = 'regular_rate_cents'")
        conn.execute(
            "INSERT INTO settings(key, value) VALUES ('default_regular_rate', '25.50')"
        )
    report = ReportService(db).build_report(date(2026, 6, 12), date(2026, 6, 12), employee_id=1)

    assert report.rows[0].regular_amount_cents == 20400
    assert report.rows[0].total_amount_cents == 20400


def test_attended_row_never_falls_back_to_current_employee_rates(db):
    add_attendance(
        db,
        employee_id=2,
        work_date="2026-06-12",
        start_time="08:00",
        end_time="11:00",
        duration_minutes=180,
        regular_minutes=180,
        overtime_minutes=0,
        regular_rate_cents=None,
        overtime_rate_cents=None,
    )
    report = ReportService(db).build_report(date(2026, 6, 12), date(2026, 6, 12), employee_id=2)

    assert report.rows[0].regular_minutes == 480
    assert report.rows[0].overtime_minutes == 180
    assert report.rows[0].total_amount_cents == 0


def test_legacy_arabic_digit_attendance_dates_are_normalized(db):
    with db.connection() as conn:
        conn.execute(
            "UPDATE attendance SET work_date = '٢٠٢٦-٠٦-٠١' WHERE employee_id = 1 AND work_date = '2026-06-01'"
        )
    report = ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 1), employee_id=1)

    assert report.rows[0].work_date == "2026-06-01"
    assert report.rows[0].status == "حاضر"
    assert report.rows[0].duration_minutes == 360
    assert report.rows[0].total_amount_cents == 36000


def test_overnight_duration_is_derived_when_legacy_duration_is_missing(db):
    add_attendance(
        db,
        employee_id=2,
        work_date="2026-06-04",
        start_time="22:00",
        end_time="07:00",
        period="مساءً",
        duration_minutes=None,
        regular_minutes=None,
        overtime_minutes=None,
        regular_rate_cents=3000,
        overtime_rate_cents=4500,
    )

    row = ReportService(db).build_report(date(2026, 6, 4), date(2026, 6, 4), employee_id=2).rows[0]
    assert (row.duration_minutes, row.regular_minutes, row.overtime_minutes) == (540, 480, 60)
    assert (row.regular_amount_cents, row.overtime_amount_cents, row.total_amount_cents) == (24000, 4500, 28500)


def test_payroll_totals_and_metadata_use_western_digits(db):
    report = ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 12))

    totals = report.totals
    assert (totals.duration_minutes, totals.regular_minutes, totals.overtime_minutes) == (1620, 3240, 300)
    assert (totals.regular_amount_cents, totals.overtime_amount_cents, totals.total_amount_cents) == (284000, 48000, 332000)
    assert report.organization_name == "شركة الاختبار"
    assert report.currency == "ج.م"
    assert report.start == date(2026, 6, 1)
    assert report.end == date(2026, 6, 12)
    assert not any(digit in report.generated_at for digit in "٠١٢٣٤٥٦٧٨٩")


def test_report_print_settings_default_to_a4_landscape_and_5mm(db):
    report = ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 1), employee_id=1)

    assert (report.print_paper, report.print_orientation, report.print_margin_mm) == (
        "A4",
        "Landscape",
        5.0,
    )


def test_report_reads_non_default_print_settings(db):
    with db.connection() as conn:
        conn.executemany(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            [
                ("print_paper", "A5"),
                ("print_orientation", "Portrait"),
                ("print_margin_mm", "12.5"),
            ],
        )

    report = ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 1), employee_id=1)

    assert (report.print_paper, report.print_orientation, report.print_margin_mm) == (
        "A5",
        "Portrait",
        12.5,
    )


@pytest.mark.parametrize(
    ("paper", "orientation", "margin"),
    [
        ("A3", "Landscape", "5"),
        ("A4", "Diagonal", "5"),
        ("A4", "Landscape", "not-a-number"),
        ("A4", "Landscape", "nan"),
        ("A4", "Landscape", "inf"),
        ("A4", "Landscape", "-1"),
        ("A4", "Landscape", "0"),
        ("A4", "Landscape", "0.009"),
        ("A4", "Landscape", "50.001"),
        ("", "", ""),
    ],
)
def test_invalid_print_settings_fall_back_independently(db, paper, orientation, margin):
    with db.connection() as conn:
        conn.executemany(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            [
                ("print_paper", paper),
                ("print_orientation", orientation),
                ("print_margin_mm", margin),
            ],
        )

    report = ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 1), employee_id=1)

    expected_paper = paper if paper in {"A4", "A5", "Letter"} else "A4"
    expected_orientation = orientation if orientation in {"Landscape", "Portrait"} else "Landscape"
    assert report.print_paper == expected_paper
    assert report.print_orientation == expected_orientation
    assert report.print_margin_mm == 5.0


@pytest.mark.parametrize("margin", ("0.01", "50"))
def test_print_margin_accepts_inclusive_boundaries(db, margin):
    with db.connection() as conn:
        conn.execute("INSERT INTO settings(key, value) VALUES ('print_margin_mm', ?)", (margin,))

    report = ReportService(db).build_report(date(2026, 6, 1), date(2026, 6, 1), employee_id=1)

    assert report.print_margin_mm == float(margin)


def test_department_and_employee_filters(db):
    service = ReportService(db)
    administration = service.build_report(date(2026, 6, 1), date(2026, 6, 12), department="الإدارة")
    employee = service.build_report(date(2026, 6, 1), date(2026, 6, 12), employee_id=1)

    assert {row.employee_id for row in administration.rows} == {2}
    assert administration.totals.regular_minutes == 960
    assert administration.totals.total_amount_cents == 48000
    assert {row.employee_id for row in employee.rows} == {1}
    assert employee.totals.total_amount_cents == 284000


def test_existing_employee_with_nonmatching_department_returns_empty_report(db):
    report = ReportService(db).build_report(
        date(2026, 6, 1), date(2026, 6, 7), employee_id=1, department="الإدارة"
    )

    assert report.rows == []
    assert report.totals.total_amount_cents == 0


def test_department_filter_normalizes_legacy_localized_digits(db):
    with db.connection() as conn:
        conn.execute("UPDATE employees SET department = 'الإدارة ٢' WHERE id = 2")
    report = ReportService(db).build_report(
        date(2026, 6, 1), date(2026, 6, 12), department="الإدارة 2"
    )

    assert {row.employee_id for row in report.rows} == {2}
    assert {row.department for row in report.rows} == {"الإدارة 2"}


def test_regular_and_overtime_kinds_filter_rows_and_keep_matching_totals(db):
    service = ReportService(db)
    regular = service.build_report(date(2026, 6, 1), date(2026, 6, 12), employee_id=1, kind="regular")
    overtime = service.build_report(date(2026, 6, 1), date(2026, 6, 12), employee_id=1, kind="overtime")
    financial = service.build_report(date(2026, 6, 1), date(2026, 6, 12), employee_id=1, kind="financial")

    assert all(row.regular_minutes > 0 for row in regular.rows)
    assert all(row.overtime_minutes > 0 for row in overtime.rows)
    assert [row.work_date for row in overtime.rows] == ["2026-06-03", "2026-06-05"]
    assert regular.totals.regular_amount_cents == 236000
    assert regular.totals.total_amount_cents == 284000
    assert overtime.totals.duration_minutes == 780
    assert overtime.totals.overtime_minutes == 300
    assert overtime.totals.total_amount_cents == 152000
    assert len(financial.rows) == 5
    assert financial.totals.total_amount_cents == 284000


def test_financial_kind_keeps_every_friday_even_when_rates_are_zero(db):
    with db.connection() as conn:
        conn.execute("UPDATE employees SET regular_rate_cents = 0, overtime_rate_cents = 0 WHERE id = 1")
    report = ReportService(db).build_report(date(2026, 6, 12), date(2026, 6, 12), employee_id=1, kind="financial")

    assert len(report.rows) == 1
    assert report.rows[0].is_friday is True
    assert report.rows[0].status == "جمعة تلقائية"
    assert report.totals.total_amount_cents == 0


def test_dashboard_summary_includes_friday_pay_and_recent_operations(db):
    summary = ReportService(db).dashboard_summary(date(2026, 6, 5))

    assert summary["total_employees"] == 2
    assert summary["present_today"] == 1
    assert summary["preparation_minutes"] == 180
    assert summary["regular_minutes"] == 960
    assert summary["overtime_minutes"] == 180
    assert summary["total_amount_cents"] == 110000
    assert summary["recent"][0]["action"] == "تسجيل حضور"


def test_dashboard_summary_counts_all_employees_and_keeps_friday_rule(db):
    with db.connection() as conn:
        conn.execute("UPDATE employees SET is_active = 0 WHERE id = 2")
    summary = ReportService(db).dashboard_summary(date(2026, 6, 5))

    assert summary["total_employees"] == 2
    assert summary["present_today"] == 1
    assert summary["regular_minutes"] == 960
    assert summary["total_amount_cents"] == 110000


def test_financial_summary_aggregates_employees_departments_and_period(db):
    summary = ReportService(db).financial_summary(date(2026, 6, 1), date(2026, 6, 12))

    assert summary["total_amount_cents"] == 332000
    assert summary["totals"].regular_amount_cents == 284000
    assert summary["totals"].overtime_amount_cents == 48000
    assert [(row["employee_no"], row["total_amount_cents"]) for row in summary["rows"]] == [
        ("E001", 284000),
        ("E002", 48000),
    ]
    assert [(row["department"], row["total_amount_cents"]) for row in summary["departments"]] == [
        ("الإدارة", 48000),
        ("الإنتاج", 284000),
    ]
    filtered = ReportService(db).financial_summary(date(2026, 6, 1), date(2026, 6, 12), department="الإنتاج")
    assert filtered["total_amount_cents"] == 284000
    assert len(filtered["rows"]) == 1


@pytest.mark.parametrize(
    ("start", "end", "kwargs"),
    [
        (date(2026, 6, 3), date(2026, 6, 1), {}),
        (date(2026, 6, 1), date(2026, 6, 3), {"kind": "unknown"}),
        (date(2026, 6, 1), date(2026, 6, 3), {"employee_id": 999}),
    ],
)
def test_invalid_report_requests_raise_validation_error(db, start, end, kwargs):
    with pytest.raises(ValueError):
        ReportService(db).build_report(start, end, **kwargs)


def test_string_dates_and_western_digit_normalization(db):
    with db.connection() as conn:
        conn.execute("UPDATE employees SET employee_no = 'E٠٠١' WHERE id = 1")
    report = ReportService(db).build_report("2026-06-01", "2026-06-01", employee_id=1)

    assert report.rows[0].employee_no == "E001"
    assert report.rows[0].work_date == "2026-06-01"
