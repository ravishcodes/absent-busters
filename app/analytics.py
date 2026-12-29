"""Pure validation, normalization, and analytics logic for Absent Busters."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import date as Date, datetime
from typing import Iterable

from app.models import (
    ATTENDED_STATUSES,
    DEFAULT_THRESHOLD,
    VALID_STATUSES,
    AttendanceRecord,
    StudentSummary,
    SubjectSummary,
)

# Common typo fixes encountered in legacy CSV data
_SUBJECT_FIXES: dict[str, str] = {
    "pyhton": "Python",
    "phyton": "Python",
    "mathemetics": "Mathematics",
    "algorithims": "Algorithms",
}

_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
)

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_whitespace(value: str) -> str:
    """Trim leading/trailing whitespace and collapse internal runs."""
    return _WHITESPACE_RE.sub(" ", value.strip())


def normalize_name(name: str) -> str:
    """Normalize a student name consistently while preserving initials/acronyms."""
    cleaned = normalize_whitespace(name)
    if not cleaned:
        return ""
    return " ".join(
        word if (word.isupper() and len(word) <= 3) else word.capitalize()
        for word in cleaned.split(" ")
    )


def normalize_subject(subject: str) -> str:
    """Normalize a subject name and fix known common misspellings."""
    cleaned = normalize_whitespace(subject)
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    if lowered in _SUBJECT_FIXES:
        return _SUBJECT_FIXES[lowered]
    # Preserve short uppercase acronyms like DBMS, OS, AI, ML, DSA
    return " ".join(
        word if (word.isupper() and len(word) <= 5) else word.capitalize()
        for word in cleaned.split(" ")
    )


def normalize_status(status: str) -> str:
    """Validate and canonicalize an attendance status value."""
    cleaned = normalize_whitespace(status).capitalize()
    if cleaned not in VALID_STATUSES:
        allowed = ", ".join(VALID_STATUSES)
        raise ValueError(f"Invalid status '{status}'. Expected one of: {allowed}.")
    return cleaned


def normalize_date(raw_date: str) -> str:
    """Parse common date formats and return canonical ISO YYYY-MM-DD."""
    cleaned = normalize_whitespace(raw_date)
    if not cleaned:
        raise ValueError("Date cannot be empty.")
    for fmt in _DATE_FORMATS:
        try:
            parsed = datetime.strptime(cleaned, fmt).date()
            return parsed.isoformat()
        except ValueError:
            continue
    raise ValueError(
        f"Invalid date '{raw_date}'. Use YYYY-MM-DD or DD-MM-YYYY (e.g., {Date.today().isoformat()})."
    )


def today_iso() -> str:
    """Return today's date in canonical ISO YYYY-MM-DD format."""
    return Date.today().isoformat()


def parse_student_list(raw_text: str) -> list[str]:
    """Split comma/newline-separated student names, strip blanks, and deduplicate."""
    if not raw_text:
        return []
    tokens = re.split(r"[,\n;]+", raw_text)
    seen: set[str] = set()
    result: list[str] = []
    for token in tokens:
        name = normalize_name(token)
        if not name:
            continue
        key = name.lower()
        if key not in seen:
            seen.add(key)
            result.append(name)
    return result


def calculate_recovery_metrics(
    attended: int, total: int, threshold: float = DEFAULT_THRESHOLD
) -> tuple[int, int]:
    """Calculate (classes_needed_to_reach, safe_to_miss_buffer) for a target threshold.

    - If current attendance is below threshold: returns minimum consecutive
      attended classes required to reach >= threshold (0 if already met or unreachable at 100%).
    - If current attendance meets threshold: returns maximum consecutive classes
      that can be missed while remaining >= threshold.
    """
    if total <= 0:
        return 0, 0

    t = max(0.0, min(100.0, threshold)) / 100.0
    pct = attended / total

    if pct + 1e-12 < t:
        if t >= 1.0:
            # Mathematically cannot recover to 100% once a class is missed
            return -1, 0
        needed = math.ceil((t * total - attended) / (1.0 - t) - 1e-12)
        return max(0, needed), 0

    if t <= 0.0:
        return 0, 999
    can_miss = math.floor((attended / t) - total + 1e-12)
    return 0, max(0, can_miss)


def classify_risk(percentage: float, threshold: float = DEFAULT_THRESHOLD) -> str:
    """Classify attendance risk level relative to the configured threshold."""
    if percentage >= threshold:
        return "On Track"
    if percentage >= max(0.0, threshold - 10.0):
        return "Watch"
    return "At Risk"


def compute_recent_trend(records: Iterable[AttendanceRecord]) -> str:
    """Compare the first half vs second half of a student's chronological attendance."""
    ordered = sorted(records, key=lambda r: (r.date, r.subject))
    if len(ordered) < 4:
        return "Stable"

    mid = len(ordered) // 2
    first_half = ordered[:mid]
    second_half = ordered[mid:]

    first_rate = sum(1 for r in first_half if r.status in ATTENDED_STATUSES) / len(first_half)
    second_rate = sum(1 for r in second_half if r.status in ATTENDED_STATUSES) / len(second_half)
    delta = (second_rate - first_rate) * 100.0

    if delta >= 10.0:
        return "Improving"
    if delta <= -10.0:
        return "Declining"
    return "Stable"


def calculate_class_status(
    records: Iterable[AttendanceRecord],
    threshold: float = DEFAULT_THRESHOLD,
) -> list[SubjectSummary]:
    """Aggregate attendance status by subject across ALL dates (fixes legacy overwrite bug)."""
    buckets: dict[str, dict[str, object]] = defaultdict(
        lambda: {"present": 0, "late": 0, "absent": 0, "dates": set()}
    )
    for rec in records:
        bucket = buckets[rec.subject]
        if rec.status == "Present":
            bucket["present"] = int(bucket["present"]) + 1  # type: ignore[arg-type]
        elif rec.status == "Late":
            bucket["late"] = int(bucket["late"]) + 1  # type: ignore[arg-type]
        else:
            bucket["absent"] = int(bucket["absent"]) + 1  # type: ignore[arg-type]
        bucket["dates"].add(rec.date)  # type: ignore[attr-defined]

    summaries: list[SubjectSummary] = []
    for subject in sorted(buckets.keys()):
        b = buckets[subject]
        present = int(b["present"])  # type: ignore[arg-type]
        late = int(b["late"])  # type: ignore[arg-type]
        absent = int(b["absent"])  # type: ignore[arg-type]
        total = present + late + absent
        attended = present + late
        pct = (attended / total * 100.0) if total > 0 else 0.0
        status = "Good Attendance" if pct >= threshold else "Needs Improvement"
        summaries.append(
            SubjectSummary(
                subject=subject,
                present=present,
                late=late,
                absent=absent,
                total=total,
                sessions=len(b["dates"]),  # type: ignore[arg-type]
                percentage=round(pct, 2),
                status=status,
            )
        )
    return summaries


def calculate_student_summaries(
    records: Iterable[AttendanceRecord],
    threshold: float = DEFAULT_THRESHOLD,
    subject_filter: str | None = None,
) -> list[StudentSummary]:
    """Aggregate per-student percentages, recovery math, risk level, and trend."""
    grouped: dict[str, list[AttendanceRecord]] = defaultdict(list)
    for rec in records:
        if subject_filter and subject_filter != "All Subjects" and rec.subject != subject_filter:
            continue
        grouped[rec.student].append(rec)

    summaries: list[StudentSummary] = []
    for student in sorted(grouped.keys()):
        recs = grouped[student]
        present = sum(1 for r in recs if r.status == "Present")
        late = sum(1 for r in recs if r.status == "Late")
        absent = sum(1 for r in recs if r.status == "Absent")
        total = present + late + absent
        attended = present + late
        pct = (attended / total * 100.0) if total > 0 else 0.0
        needed, safe = calculate_recovery_metrics(attended, total, threshold)
        risk = classify_risk(pct, threshold)
        trend = compute_recent_trend(recs)
        summaries.append(
            StudentSummary(
                student=student,
                present=present,
                late=late,
                absent=absent,
                total=total,
                percentage=round(pct, 2),
                risk_level=risk,
                classes_needed=needed,
                safe_to_miss=safe,
                trend=trend,
            )
        )
    return summaries


def calculate_daily_subject_trend(
    records: Iterable[AttendanceRecord],
    subject_filter: str | None = None,
) -> tuple[list[str], list[float]]:
    """Return chronologically sorted (dates, attendance_percentages) for charting."""
    buckets: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [attended, total]
    for rec in records:
        if subject_filter and subject_filter != "All Subjects" and rec.subject != subject_filter:
            continue
        if rec.status in ATTENDED_STATUSES:
            buckets[rec.date][0] += 1
        buckets[rec.date][1] += 1

    dates = sorted(buckets.keys())
    percentages = [
        round((buckets[d][0] / buckets[d][1]) * 100.0, 2) if buckets[d][1] > 0 else 0.0
        for d in dates
    ]
    return dates, percentages


def calculate_dashboard_kpis(
    records: Iterable[AttendanceRecord],
    threshold: float = DEFAULT_THRESHOLD,
) -> dict[str, object]:
    """Compute top-level KPI metrics for the dashboard overview."""
    rec_list = list(records)
    if not rec_list:
        return {
            "total_records": 0,
            "unique_students": 0,
            "unique_subjects": 0,
            "unique_dates": 0,
            "overall_percentage": 0.0,
            "at_risk_count": 0,
            "watch_count": 0,
            "top_subject": "—",
            "lowest_subject": "—",
        }

    total = len(rec_list)
    attended = sum(1 for r in rec_list if r.status in ATTENDED_STATUSES)
    subjects = calculate_class_status(rec_list, threshold)
    students = calculate_student_summaries(rec_list, threshold)

    sorted_subjects = sorted(subjects, key=lambda s: s.percentage, reverse=True)
    return {
        "total_records": total,
        "unique_students": len(students),
        "unique_subjects": len(subjects),
        "unique_dates": len({r.date for r in rec_list}),
        "overall_percentage": round((attended / total) * 100.0, 2),
        "at_risk_count": sum(1 for s in students if s.risk_level == "At Risk"),
        "watch_count": sum(1 for s in students if s.risk_level == "Watch"),
        "top_subject": f"{sorted_subjects[0].subject} ({sorted_subjects[0].percentage:.1f}%)"
        if sorted_subjects
        else "—",
        "lowest_subject": f"{sorted_subjects[-1].subject} ({sorted_subjects[-1].percentage:.1f}%)"
        if sorted_subjects
        else "—",
    }
