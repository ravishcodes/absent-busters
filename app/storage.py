"""SQLite persistence and safe UTF-8 CSV import/export for Absent Busters."""

from __future__ import annotations

import csv
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.analytics import (
    calculate_student_summaries,
    normalize_date,
    normalize_name,
    normalize_status,
    normalize_subject,
)
from app.models import AttendanceRecord, DEFAULT_THRESHOLD, ImportResult

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DB_PATH = DATA_DIR / "attendance.db"
SAMPLE_CSV_PATH = DATA_DIR / "sample_attendance.csv"

_EXPECTED_HEADER = ("date", "subject", "student", "status")


class AttendanceRepository:
    """Manages attendance records, settings, and roster metadata in SQLite."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    student TEXT NOT NULL,
                    status TEXT NOT NULL CHECK(status IN ('Present', 'Absent', 'Late')),
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(date, subject, student)
                );
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_attendance_date_subject
                ON attendance(date, subject);
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('threshold', ?);",
                (str(DEFAULT_THRESHOLD),),
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('theme', 'light');"
            )

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?;", (key,)
            ).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value;
                """,
                (key, str(value)),
            )

    def get_threshold(self) -> float:
        raw = self.get_setting("threshold", str(DEFAULT_THRESHOLD))
        try:
            val = float(raw)
            return max(1.0, min(100.0, val))
        except ValueError:
            return DEFAULT_THRESHOLD

    def set_threshold(self, value: float) -> None:
        clamped = max(1.0, min(100.0, float(value)))
        self.set_setting("threshold", f"{clamped:.1f}")

    # ------------------------------------------------------------------
    # CRUD Operations
    # ------------------------------------------------------------------
    def count_records(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM attendance;").fetchone()
        return int(row["cnt"]) if row else 0

    def find_existing_students(
        self, raw_date: str, raw_subject: str, students: list[str]
    ) -> list[str]:
        """Return students that already have an entry for (date, subject)."""
        iso_date = normalize_date(raw_date)
        subject = normalize_subject(raw_subject)
        normalized = [normalize_name(s) for s in students if normalize_name(s)]
        if not normalized:
            return []
        placeholders = ",".join("?" for _ in normalized)
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT student FROM attendance
                WHERE date = ? AND subject = ? AND student IN ({placeholders});
                """,
                (iso_date, subject, *normalized),
            ).fetchall()
        return [str(r["student"]) for r in rows]

    def upsert_records(
        self,
        records: list[AttendanceRecord],
        overwrite: bool = True,
    ) -> tuple[int, int]:
        """Insert or optionally update attendance records. Returns (inserted, updated)."""
        inserted = 0
        updated = 0
        with self._connect() as conn:
            for rec in records:
                iso_date = normalize_date(rec.date)
                subject = normalize_subject(rec.subject)
                student = normalize_name(rec.student)
                status = normalize_status(rec.status)
                if not subject or not student:
                    raise ValueError("Subject and student name cannot be empty.")

                existing = conn.execute(
                    """
                    SELECT id, status FROM attendance
                    WHERE date = ? AND subject = ? AND student = ?;
                    """,
                    (iso_date, subject, student),
                ).fetchone()

                if existing is None:
                    conn.execute(
                        """
                        INSERT INTO attendance (date, subject, student, status)
                        VALUES (?, ?, ?, ?);
                        """,
                        (iso_date, subject, student, status),
                    )
                    inserted += 1
                elif overwrite:
                    conn.execute(
                        "UPDATE attendance SET status = ? WHERE id = ?;",
                        (status, int(existing["id"])),
                    )
                    updated += 1
        return inserted, updated

    def fetch_records(
        self,
        search_query: str = "",
        subject_filter: str = "All Subjects",
        status_filter: str = "All Statuses",
        date_from: str = "",
        date_to: str = "",
    ) -> list[AttendanceRecord]:
        """Fetch filtered attendance records ordered newest date first."""
        clauses: list[str] = []
        params: list[object] = []

        if search_query.strip():
            q = f"%{search_query.strip()}%"
            clauses.append("(student LIKE ? OR subject LIKE ? OR date LIKE ?)")
            params.extend([q, q, q])

        if subject_filter and subject_filter != "All Subjects":
            clauses.append("subject = ?")
            params.append(subject_filter)

        if status_filter and status_filter != "All Statuses":
            clauses.append("status = ?")
            params.append(status_filter)

        if date_from.strip():
            clauses.append("date >= ?")
            params.append(normalize_date(date_from))

        if date_to.strip():
            clauses.append("date <= ?")
            params.append(normalize_date(date_to))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT id, date, subject, student, status
            FROM attendance
            {where_sql}
            ORDER BY date DESC, subject ASC, student ASC;
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            AttendanceRecord(
                record_id=int(r["id"]),
                date=str(r["date"]),
                subject=str(r["subject"]),
                student=str(r["student"]),
                status=str(r["status"]),
            )
            for r in rows
        ]

    def update_record_status(self, record_id: int, new_status: str) -> None:
        status = normalize_status(new_status)
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE attendance SET status = ? WHERE id = ?;",
                (status, int(record_id)),
            )
            if cur.rowcount == 0:
                raise LookupError(f"Record #{record_id} not found.")

    def delete_records(self, record_ids: list[int]) -> int:
        if not record_ids:
            return 0
        placeholders = ",".join("?" for _ in record_ids)
        with self._connect() as conn:
            cur = conn.execute(
                f"DELETE FROM attendance WHERE id IN ({placeholders});",
                [int(rid) for rid in record_ids],
            )
            return int(cur.rowcount)

    def clear_all_records(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM attendance;")

    def list_students(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT student FROM attendance ORDER BY student ASC;"
            ).fetchall()
        return [str(r["student"]) for r in rows]

    def list_subjects(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT subject FROM attendance ORDER BY subject ASC;"
            ).fetchall()
        return [str(r["subject"]) for r in rows]

    def list_dates(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT date FROM attendance ORDER BY date DESC;"
            ).fetchall()
        return [str(r["date"]) for r in rows]

    def fetch_session_map(self, raw_date: str, raw_subject: str) -> dict[str, str]:
        """Return {student: status} already recorded for a specific date and subject."""
        iso_date = normalize_date(raw_date)
        subject = normalize_subject(raw_subject)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT student, status FROM attendance WHERE date = ? AND subject = ?;",
                (iso_date, subject),
            ).fetchall()
        return {str(r["student"]): str(r["status"]) for r in rows}

    # ------------------------------------------------------------------
    # CSV Import & Atomic Export (supports legacy headerless CSV)
    # ------------------------------------------------------------------
    def import_csv(self, csv_path: Path | str, overwrite: bool = True) -> ImportResult:
        """Import attendance records from a UTF-8 CSV (with or without header row)."""
        path = Path(csv_path)
        if not path.exists():
            raise FileNotFoundError(f"CSV file not found: {path}")

        valid_records: list[AttendanceRecord] = []
        warnings: list[str] = []
        skipped = 0

        # Use utf-8-sig to gracefully strip BOM if saved from Excel
        with path.open(mode="r", encoding="utf-8-sig", newline="") as file:
            reader = csv.reader(file)
            for line_num, row in enumerate(reader, start=1):
                if not row or all(not cell.strip() for cell in row):
                    continue
                if line_num == 1 and tuple(c.strip().lower() for c in row[:4]) == _EXPECTED_HEADER:
                    continue
                if len(row) != 4:
                    skipped += 1
                    warnings.append(f"Line {line_num}: expected 4 columns, got {len(row)}.")
                    continue

                raw_date, raw_subject, raw_student, raw_status = row
                try:
                    iso_date = normalize_date(raw_date)
                    subject = normalize_subject(raw_subject)
                    student = normalize_name(raw_student)
                    status = normalize_status(raw_status)
                    if not subject or not student:
                        raise ValueError("Subject or student name is blank.")
                    valid_records.append(
                        AttendanceRecord(
                            date=iso_date,
                            subject=subject,
                            student=student,
                            status=status,
                        )
                    )
                except ValueError as exc:
                    skipped += 1
                    warnings.append(f"Line {line_num}: {exc}")

        inserted, updated = self.upsert_records(valid_records, overwrite=overwrite)
        return ImportResult(
            imported=inserted,
            updated=updated,
            skipped_rows=skipped,
            warnings=warnings,
        )

    def _atomic_write_csv(self, target_path: Path | str, header: list[str], rows: list[list[object]]) -> Path:
        """Write CSV atomically via a temporary file + os.replace to prevent corruption."""
        dest = Path(target_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".ab_", suffix=".csv", dir=str(dest.parent))
        try:
            with os.fdopen(fd, mode="w", encoding="utf-8", newline="") as tmp_file:
                writer = csv.writer(tmp_file)
                writer.writerow(header)
                writer.writerows(rows)
            os.replace(tmp_name, dest)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return dest

    def export_csv(
        self,
        target_path: Path | str,
        records: list[AttendanceRecord] | None = None,
    ) -> Path:
        """Export raw attendance records to a clean UTF-8 CSV with header."""
        data = records if records is not None else self.fetch_records()
        rows = [[r.date, r.subject, r.student, r.status] for r in data]
        return self._atomic_write_csv(
            target_path, ["date", "subject", "student", "status"], rows
        )

    def export_summary_csv(
        self,
        target_path: Path | str,
        threshold: float | None = None,
    ) -> Path:
        """Export per-student analytics summary and 75% recovery report to CSV."""
        active_threshold = threshold if threshold is not None else self.get_threshold()
        records = self.fetch_records()
        summaries = calculate_student_summaries(records, active_threshold)
        rows = [
            [
                s.student,
                s.present,
                s.late,
                s.absent,
                s.total,
                f"{s.percentage:.2f}",
                s.risk_level,
                "Unreachable" if s.classes_needed == -1 else s.classes_needed,
                s.safe_to_miss,
                s.trend,
            ]
            for s in summaries
        ]
        return self._atomic_write_csv(
            target_path,
            [
                "student",
                "present",
                "late",
                "absent",
                "total",
                "percentage",
                "risk_level",
                "classes_needed_for_target",
                "safe_to_miss",
                "trend",
            ],
            rows,
        )

    def seed_sample_data_if_empty(self, sample_csv: Path | str | None = None) -> int:
        """Seed the database from the synthetic sample CSV if no records exist."""
        if self.count_records() > 0:
            return 0
        src = Path(sample_csv) if sample_csv is not None else SAMPLE_CSV_PATH
        if not src.exists():
            return 0
        result = self.import_csv(src, overwrite=False)
        return result.imported
