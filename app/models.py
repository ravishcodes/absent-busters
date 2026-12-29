"""Data models and constants for Absent Busters."""

from __future__ import annotations

from dataclasses import dataclass

VALID_STATUSES: tuple[str, ...] = ("Present", "Absent", "Late")
ATTENDED_STATUSES: frozenset[str] = frozenset({"Present", "Late"})
DEFAULT_THRESHOLD: float = 75.0


@dataclass(frozen=True)
class AttendanceRecord:
    """Represents a single student attendance entry for a date and subject."""

    date: str  # Canonical ISO format: YYYY-MM-DD
    subject: str
    student: str
    status: str
    record_id: int | None = None


@dataclass(frozen=True)
class SubjectSummary:
    """Aggregated attendance metrics for a single subject across all dates."""

    subject: str
    present: int
    late: int
    absent: int
    total: int
    sessions: int
    percentage: float
    status: str


@dataclass(frozen=True)
class StudentSummary:
    """Aggregated attendance metrics and recovery plan for a student."""

    student: str
    present: int
    late: int
    absent: int
    total: int
    percentage: float
    risk_level: str  # "On Track", "Watch", "At Risk"
    classes_needed: int  # Consecutive classes to attend to reach threshold
    safe_to_miss: int  # Consecutive classes that can be missed while staying >= threshold
    trend: str  # "Improving", "Stable", "Declining"


@dataclass(frozen=True)
class ImportResult:
    """Summary returned after importing attendance records from CSV."""

    imported: int
    updated: int
    skipped_rows: int
    warnings: list[str]
