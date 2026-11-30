from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class User:
    id: int
    username: str
    full_name: str
    role: str
    is_active: bool


@dataclass(frozen=True, slots=True)
class WorkBreakdown:
    regular_minutes: int
    overtime_minutes: int
    total_minutes: int


@dataclass(frozen=True, slots=True)
class AmountBreakdown:
    regular_amount_cents: int
    overtime_amount_cents: int
    total_amount_cents: int
