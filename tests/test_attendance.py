from __future__ import annotations

from datetime import date

import pytest


def test_duplicate_employee_date_is_rejected_and_existing_record_is_unchanged(
    attendance, employees, admin, employee_data, core_errors
):
    employee_id = employees.add_employee(employee_data, admin)
    data = {
        "employee_id": employee_id,
        "work_date": "2025-01-06",
        "start_time": "08:00",
        "end_time": "16:00",
        "period": "صباحاً",
        "notes": "الأول",
    }
    record_id = attendance.save_attendance(data, admin)
    duplicate = dict(data, start_time="09:00", end_time="17:00", notes="مكرر")
    with pytest.raises(core_errors.ConflictError):
        attendance.save_attendance(duplicate, admin)
    records = attendance.list_records(employee_id=employee_id)
    assert len(records) == 1
    assert records[0]["id"] == record_id
    assert records[0]["notes"] == "الأول"



def test_report_rows_include_every_friday_even_without_attendance(
    attendance, employees, admin, employee_data
):
    employee_id = employees.add_employee(employee_data, admin)
    attendance.save_attendance(
        {
            "employee_id": employee_id,
            "work_date": date(2025, 1, 3),
            "start_time": "08:00",
            "end_time": "11:00",
            "period": "صباحاً",
            "notes": "تحضير الجمعة",
        },
        admin,
    )
    rows = attendance.report_rows(
        start=date(2025, 1, 3), end=date(2025, 1, 12), employee_id=employee_id
    )
    fridays = [row for row in rows if row["day_name"] == "الجمعة"]
    assert [row["work_date"] for row in fridays] == ["2025-01-03", "2025-01-10"]
    assert fridays[0]["has_attendance"] is True
    assert (fridays[0]["regular_minutes"], fridays[0]["overtime_minutes"]) == (480, 180)
    assert fridays[1]["has_attendance"] is False
    assert fridays[1]["attendance_id"] is None
    assert (fridays[1]["regular_minutes"], fridays[1]["overtime_minutes"]) == (480, 0)
    assert fridays[1]["total_amount_cents"] == 20400


def test_wages_use_integer_cents_and_attendance_rate_snapshots(
    calculations, attendance, employees, admin, employee_data, database
):
    employee_id = employees.add_employee(employee_data, admin)
    monday = {
        "employee_id": employee_id,
        "work_date": date(2025, 1, 6),
        "start_time": "08:00",
        "end_time": "18:00",
        "period": "صباحاً",
        "notes": "10 ساعات",
    }
    preview = attendance.preview(monday)
    assert preview["duration_minutes"] == 600
    assert preview["regular_amount_cents"] == 20400
    assert preview["overtime_amount_cents"] == 8050
    assert preview["total_amount_cents"] == 28450
    record_id = attendance.save_attendance(monday, admin)

    friday = dict(monday, work_date=date(2025, 1, 3), start_time="08:00", end_time="11:00")
    friday_preview = attendance.preview(friday)
    assert friday_preview["regular_amount_cents"] == 20400
    assert friday_preview["overtime_amount_cents"] == 12075
    assert friday_preview["total_amount_cents"] == 32475

    employees.update_employee(
        employee_id, {"regular_rate": "99.99", "overtime_rate": "100.00"}, admin
    )
    assert attendance.get_record(record_id)["regular_rate_cents"] == 2550
    assert attendance.get_record(record_id)["overtime_rate_cents"] == 4025
    assert attendance.get_record(record_id)["total_amount_cents"] == 28450

    attendance.update_attendance(id=record_id, data={"end_time": "16:00", "notes": "تعديل"}, actor=admin)
    updated = attendance.get_record(record_id)
    assert updated["duration_minutes"] == 480
    assert updated["regular_amount_cents"] == 20400
    assert updated["overtime_amount_cents"] == 0
    assert updated["total_amount_cents"] == 20400
    assert updated["regular_rate_cents"] == 2550

    with database.connection() as connection:
        stored = connection.execute(
            "SELECT regular_rate_cents, overtime_rate_cents FROM employees WHERE id = ?",
            (employee_id,),
        ).fetchone()
        assert tuple(stored) == (9999, 10000)
    amounts = calculations.calculate_amounts(
        calculations.calculate_breakdown(date(2025, 1, 6), 1), 100, 200
    )
    assert amounts.total_amount_cents == 2


def test_report_rows_exclude_pre_hire_fridays_but_keep_actual_anomalous_attendance(
    attendance, employees, admin, employee_data
):
    employee_id = employees.add_employee(dict(employee_data, hire_date="2025-01-15"), admin)
    attendance.save_attendance(
        {
            "employee_id": employee_id,
            "work_date": date(2025, 1, 3),
            "start_time": "08:00",
            "end_time": "11:00",
            "period": "صباحاً",
            "notes": "حضور فعلي قبل التعيين",
        },
        admin,
    )

    rows = attendance.report_rows(date(2025, 1, 3), date(2025, 1, 17), employee_id)
    fridays = [row for row in rows if row["day_name"] == "الجمعة"]

    assert [row["work_date"] for row in fridays] == ["2025-01-03", "2025-01-17"]
    assert fridays[0]["has_attendance"] is True
    assert fridays[0]["notes"] == "حضور فعلي قبل التعيين"
    assert fridays[1]["has_attendance"] is False


def test_report_rows_support_single_day_at_date_max(attendance, employees, admin, employee_data):
    employee_id = employees.add_employee(dict(employee_data, hire_date=date.max), admin)

    rows = attendance.report_rows(date.max, date.max, employee_id)

    assert len(rows) == 1
    assert rows[0]["work_date"] == "9999-12-31"
    assert rows[0]["has_attendance"] is False


def test_persian_digits_are_rejected_in_attendance_validation(
    attendance, employees, admin, employee_data, core_errors
):
    employee_id = employees.add_employee(employee_data, admin)

    with pytest.raises(core_errors.ValidationError):
        attendance.save_attendance(
            {
                "employee_id": employee_id,
                "work_date": date(2025, 1, 6),
                "start_time": "08:00",
                "end_time": "16:00",
                "period": "صباحاً",
                "notes": "یادداشت ۱۲۳۴۵۶۷۸۹۰",
            },
            admin,
        )

    assert attendance.list_records(employee_id=employee_id) == []
