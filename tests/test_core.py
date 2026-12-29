"""Unit tests for Absent Busters analytics, validation, and SQLite storage.

Compatible with both `python -m unittest` and `pytest`.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.analytics import (
    calculate_class_status,
    calculate_daily_subject_trend,
    calculate_dashboard_kpis,
    calculate_recovery_metrics,
    calculate_student_summaries,
    classify_risk,
    compute_recent_trend,
    normalize_date,
    normalize_name,
    normalize_status,
    normalize_subject,
    parse_student_list,
)
from app.models import AttendanceRecord
from app.storage import AttendanceRepository


class TestValidationAndNormalization(unittest.TestCase):
    def test_normalize_date_accepts_multiple_formats(self) -> None:
        self.assertEqual(normalize_date("2025-06-28"), "2025-06-28")
        self.assertEqual(normalize_date("28-06-2025"), "2025-06-28")
        self.assertEqual(normalize_date("28/06/2025"), "2025-06-28")
        self.assertEqual(normalize_date("28 June 2025"), "2025-06-28")
        self.assertEqual(normalize_date("  28 Jun 2025  "), "2025-06-28")

    def test_normalize_date_rejects_invalid(self) -> None:
        with self.assertRaises(ValueError):
            normalize_date("")
        with self.assertRaises(ValueError):
            normalize_date("32-13-2025")
        with self.assertRaises(ValueError):
            normalize_date("not-a-date")

    def test_normalize_subject_fixes_legacy_typo(self) -> None:
        self.assertEqual(normalize_subject("Pyhton"), "Python")
        self.assertEqual(normalize_subject("  pyhton  "), "Python")
        self.assertEqual(normalize_subject("DBMS"), "DBMS")
        self.assertEqual(normalize_subject("computer networks"), "Computer Networks")

    def test_normalize_name_and_parse_student_list(self) -> None:
        self.assertEqual(normalize_name("  jayant   kriplani "), "Jayant Kriplani")
        # Fixes legacy bug where "".split(",") produced [""]
        self.assertEqual(parse_student_list(""), [])
        self.assertEqual(parse_student_list(" , , ; "), [])
        self.assertEqual(
            parse_student_list("Alice, bob, , ALICE,  charlie ;"),
            ["Alice", "Bob", "Charlie"],
        )

    def test_normalize_status(self) -> None:
        self.assertEqual(normalize_status("present"), "Present")
        self.assertEqual(normalize_status("LATE"), "Late")
        self.assertEqual(normalize_status("Absent"), "Absent")
        with self.assertRaises(ValueError):
            normalize_status("Excused")


class TestAnalytics(unittest.TestCase):
    def test_class_status_aggregates_across_all_dates(self) -> None:
        """Regression test for legacy bug that overwrote class_status per date."""
        records = [
            AttendanceRecord("2026-10-01", "Python", "Aarav", "Present"),
            AttendanceRecord("2026-10-01", "Python", "Diya", "Present"),
            AttendanceRecord("2026-10-02", "Python", "Aarav", "Absent"),
            AttendanceRecord("2026-10-02", "Python", "Diya", "Absent"),
        ]
        summaries = calculate_class_status(records, threshold=75.0)
        self.assertEqual(len(summaries), 1)
        py = summaries[0]
        # Legacy code reported 0% (only last date); fixed code aggregates to 50%
        self.assertEqual(py.total, 4)
        self.assertEqual(py.present, 2)
        self.assertEqual(py.absent, 2)
        self.assertEqual(py.sessions, 2)
        self.assertAlmostEqual(py.percentage, 50.0)
        self.assertEqual(py.status, "Needs Improvement")

    def test_recovery_metrics(self) -> None:
        # 6/10 = 60%, need x such that (6+x)/(10+x) >= 0.75 => x >= 6
        self.assertEqual(calculate_recovery_metrics(6, 10, 75.0), (6, 0))
        # 8/10 = 80%, can miss x such that 8/(10+x) >= 0.75 => x <= 0.66 => 0
        self.assertEqual(calculate_recovery_metrics(8, 10, 75.0), (0, 0))
        # 9/10 = 90%, can miss 2 => 9/12 = 75%
        self.assertEqual(calculate_recovery_metrics(9, 10, 75.0), (0, 2))
        # 100% target cannot be recovered after missing once
        self.assertEqual(calculate_recovery_metrics(4, 5, 100.0), (-1, 0))
        # Empty total safe guard
        self.assertEqual(calculate_recovery_metrics(0, 0, 75.0), (0, 0))

    def test_classify_risk(self) -> None:
        self.assertEqual(classify_risk(80.0, 75.0), "On Track")
        self.assertEqual(classify_risk(75.0, 75.0), "On Track")
        self.assertEqual(classify_risk(70.0, 75.0), "Watch")
        self.assertEqual(classify_risk(60.0, 75.0), "At Risk")

    def test_trend_detection_and_daily_series(self) -> None:
        declining = [
            AttendanceRecord("2026-10-01", "DBMS", "Aarav", "Present"),
            AttendanceRecord("2026-10-02", "DBMS", "Aarav", "Present"),
            AttendanceRecord("2026-10-03", "DBMS", "Aarav", "Absent"),
            AttendanceRecord("2026-10-04", "DBMS", "Aarav", "Absent"),
        ]
        self.assertEqual(compute_recent_trend(declining), "Declining")

        dates, pcts = calculate_daily_subject_trend(declining, "DBMS")
        self.assertEqual(dates, ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04"])
        self.assertEqual(pcts, [100.0, 100.0, 0.0, 0.0])

    def test_empty_records_handled_gracefully(self) -> None:
        self.assertEqual(calculate_class_status([]), [])
        self.assertEqual(calculate_student_summaries([]), [])
        self.assertEqual(calculate_daily_subject_trend([]), ([], []))
        kpis = calculate_dashboard_kpis([])
        self.assertEqual(kpis["total_records"], 0)
        self.assertEqual(kpis["overall_percentage"], 0.0)


class TestRepository(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "test.db"
        self.repo = AttendanceRepository(self.db_path)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_upsert_overwrite_flag_and_crud(self) -> None:
        recs = [
            AttendanceRecord("28-06-2025", "Pyhton", "aarav mehta", "Present"),
            AttendanceRecord("28-06-2025", "Pyhton", "Diya Nair", "Absent"),
        ]
        ins, upd = self.repo.upsert_records(recs, overwrite=True)
        self.assertEqual((ins, upd), (2, 0))

        # Verify normalization
        fetched = self.repo.fetch_records()
        self.assertEqual(fetched[0].date, "2025-06-28")
        self.assertEqual(fetched[0].subject, "Python")
        self.assertEqual(fetched[0].student, "Aarav Mehta")

        # Skip existing when overwrite=False
        ins2, upd2 = self.repo.upsert_records(
            [AttendanceRecord("2025-06-28", "Python", "Aarav Mehta", "Absent")],
            overwrite=False,
        )
        self.assertEqual((ins2, upd2), (0, 0))

        # Update status via record_id
        rec_id = fetched[0].record_id
        assert rec_id is not None
        self.repo.update_record_status(rec_id, "Late")
        updated_row = [r for r in self.repo.fetch_records() if r.record_id == rec_id][0]
        self.assertEqual(updated_row.status, "Late")

        # Delete
        deleted = self.repo.delete_records([rec_id])
        self.assertEqual(deleted, 1)
        self.assertEqual(self.repo.count_records(), 1)

    def test_import_legacy_headerless_csv_with_malformed_row(self) -> None:
        legacy_csv = Path(self.tmpdir.name) / "legacy.csv"
        legacy_csv.write_text(
            "28 June 2025,Pyhton,jayant kriplani,Present\n"
            "bad,row,only\n"
            "invalid-date,DBMS,Alice,Present\n"
            "29 June 2025,DBMS,Alice,Late\n",
            encoding="utf-8",
        )
        res = self.repo.import_csv(legacy_csv)
        self.assertEqual(res.imported, 2)
        self.assertEqual(res.skipped_rows, 2)
        self.assertEqual(len(res.warnings), 2)
        self.assertEqual(self.repo.list_subjects(), ["DBMS", "Python"])
        self.assertIn("Jayant Kriplani", self.repo.list_students())

    def test_export_csv_and_summary_roundtrip(self) -> None:
        self.repo.upsert_records(
            [
                AttendanceRecord("2026-10-01", "DSA", "Alice", "Present"),
                AttendanceRecord("2026-10-02", "DSA", "Alice", "Absent"),
            ]
        )
        raw_out = Path(self.tmpdir.name) / "records.csv"
        sum_out = Path(self.tmpdir.name) / "summary.csv"
        self.repo.export_csv(raw_out)
        self.repo.export_summary_csv(sum_out, threshold=75.0)

        self.assertTrue(raw_out.exists())
        self.assertIn("date,subject,student,status", raw_out.read_text(encoding="utf-8"))
        summary_text = sum_out.read_text(encoding="utf-8")
        self.assertIn("classes_needed_for_target", summary_text)
        self.assertIn("Alice,1,0,1,2,50.00,At Risk,2,0,Stable", summary_text)

    def test_settings_persistence(self) -> None:
        self.repo.set_threshold(80.0)
        self.assertEqual(self.repo.get_threshold(), 80.0)
        self.repo.set_setting("theme", "dark")
        self.assertEqual(self.repo.get_setting("theme"), "dark")


if __name__ == "__main__":
    unittest.main()
