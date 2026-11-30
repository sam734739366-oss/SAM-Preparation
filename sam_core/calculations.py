from __future__ import annotations

from datetime import date, time
from decimal import Decimal, ROUND_HALF_UP

from .errors import ValidationError
from .models import AmountBreakdown, WorkBreakdown

NORMAL_DAY_MINUTES = 480
FRIDAY_WEEKDAY = 4
ARABIC_DAYS = (
    "الاثنين",
    "الثلاثاء",
    "الأربعاء",
    "الخميس",
    "الجمعة",
    "السبت",
    "الأحد",
)
_EASTERN_DIGITS = frozenset("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹")


def minutes_between(start: time, end: time) -> int:
    """Return elapsed whole minutes, treating an earlier end time as overnight."""

    if not isinstance(start, time) or not isinstance(end, time):
        raise ValidationError("start and end must be datetime.time values")
    start_minutes = start.hour * 60 + start.minute
    end_minutes = end.hour * 60 + end.minute
    if end_minutes >= start_minutes:
        return end_minutes - start_minutes
    return 24 * 60 - start_minutes + end_minutes


def calculate_breakdown(work_date: date, duration_minutes: int) -> WorkBreakdown:
    """Apply the fixed normal-day and Friday attendance rules."""

    if not isinstance(work_date, date):
        raise ValidationError("work_date must be a datetime.date")
    if isinstance(duration_minutes, bool) or not isinstance(duration_minutes, int):
        raise ValidationError("duration_minutes must be an integer")
    if duration_minutes < 0:
        raise ValidationError("duration_minutes cannot be negative")
    if work_date.weekday() == FRIDAY_WEEKDAY:
        return WorkBreakdown(NORMAL_DAY_MINUTES, duration_minutes, NORMAL_DAY_MINUTES + duration_minutes)
    regular = min(NORMAL_DAY_MINUTES, duration_minutes)
    overtime = max(0, duration_minutes - NORMAL_DAY_MINUTES)
    return WorkBreakdown(regular, overtime, duration_minutes)


def _amount_for_minutes(minutes: int, hourly_rate_cents: int) -> int:
    if isinstance(minutes, bool) or not isinstance(minutes, int) or minutes < 0:
        raise ValidationError("minutes must be a non-negative integer")
    if isinstance(hourly_rate_cents, bool) or not isinstance(hourly_rate_cents, int) or hourly_rate_cents < 0:
        raise ValidationError("hourly rate must be a non-negative integer cent value")
    amount = Decimal(minutes) * Decimal(hourly_rate_cents) / Decimal(60)
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def calculate_amounts(
    breakdown: WorkBreakdown, regular_rate_cents: int, overtime_rate_cents: int
) -> AmountBreakdown:
    """Calculate money in integer cents, rounding each component half-up once."""

    if not isinstance(breakdown, WorkBreakdown):
        raise ValidationError("breakdown must be a WorkBreakdown")
    regular = _amount_for_minutes(breakdown.regular_minutes, regular_rate_cents)
    overtime = _amount_for_minutes(breakdown.overtime_minutes, overtime_rate_cents)
    return AmountBreakdown(regular, overtime, regular + overtime)


def rate_to_cents(value: object) -> int:
    """Convert a decimal human hourly rate to an integer number of cents."""

    if isinstance(value, bool) or value is None:
        raise ValidationError("hourly rate is required")
    if isinstance(value, str) and any(character in _EASTERN_DIGITS for character in value):
        raise ValidationError("hourly rate must use Western digits only")
    try:
        rate = Decimal(str(value).strip())
    except Exception as exc:
        raise ValidationError("hourly rate must be a decimal number") from exc
    if not rate.is_finite() or rate < 0:
        raise ValidationError("hourly rate must be a finite non-negative number")
    cents = (rate * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(cents)


def cents_to_rate(cents: int) -> float:
    """Return a UI-friendly rate while all persisted calculations remain cents."""

    return round(cents / 100, 2)
