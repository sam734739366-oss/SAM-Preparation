from __future__ import annotations

from datetime import date, time


def test_six_hours_on_normal_day_are_all_regular(calculations):
    result = calculations.calculate_breakdown(date(2025, 1, 6), 360)
    assert (result.regular_minutes, result.overtime_minutes, result.total_minutes) == (360, 0, 360)


def test_eight_hours_on_normal_day_have_no_overtime(calculations):
    result = calculations.calculate_breakdown(date(2025, 1, 6), 480)
    assert (result.regular_minutes, result.overtime_minutes, result.total_minutes) == (480, 0, 480)


def test_ten_hours_on_normal_day_split_after_eight(calculations):
    result = calculations.calculate_breakdown(date(2025, 1, 6), 600)
    assert (result.regular_minutes, result.overtime_minutes, result.total_minutes) == (480, 120, 600)


def test_friday_without_attendance_has_eight_regular_hours(calculations):
    result = calculations.calculate_breakdown(date(2025, 1, 3), 0)
    assert (result.regular_minutes, result.overtime_minutes, result.total_minutes) == (480, 0, 480)


def test_friday_with_three_hours_adds_all_actual_time_as_overtime(calculations):
    result = calculations.calculate_breakdown(date(2025, 1, 3), 180)
    assert (result.regular_minutes, result.overtime_minutes, result.total_minutes) == (480, 180, 660)


def test_friday_with_ten_hours_adds_all_actual_time_as_overtime(calculations):
    result = calculations.calculate_breakdown(date(2025, 1, 3), 600)
    assert (result.regular_minutes, result.overtime_minutes, result.total_minutes) == (480, 600, 1080)


def test_overnight_22_to_07_is_nine_hours(calculations):
    assert calculations.minutes_between(time(22, 0), time(7, 0)) == 540
    result = calculations.calculate_breakdown(date(2025, 1, 6), 540)
    assert (result.regular_minutes, result.overtime_minutes, result.total_minutes) == (480, 60, 540)
