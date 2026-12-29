# Absent Busters — Attendance Tracker System

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![UI](https://img.shields.io/badge/UI-Tkinter%20%2F%20ttk-4F46E5)
![Database](https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white)
![Charts](https://img.shields.io/badge/Charts-Matplotlib-11557C)
![License](https://img.shields.io/badge/License-MIT-10B981)

A clean, modern desktop **Attendance Tracker System** built with Python, Tkinter/ttk, SQLite, and Matplotlib.

Originally created as a **1st-semester B.Tech CSE** project at Bennett University, **Absent Busters** has been refactored and modernized into a modular, tested, portfolio-ready application (`v2.0`) while keeping its original simple desktop concept intact.

---

## Key Features

- **Dashboard Overview**: At-a-glance KPI cards (overall attendance %, total records, students tracked, at-risk count), embedded subject attendance chart, and a flagged students table.
- **Smart Roster Attendance Marking**: Pick a date (validated & normalized to ISO `YYYY-MM-DD`) and subject, then mark each student individually as **Present**, **Absent**, or **Late** in a single pass — with bulk *All Present / Absent / Late* actions and overwrite protection.
- **Full Records Management (CRUD)**: Live search across student name, subject, and date; filter by subject or status; sortable scrollable table; double-click to edit status; multi-row delete; UTF-8 CSV import & export.
- **Legacy CSV Compatibility**: Automatically imports old headerless CSVs (`date,subject,student,status`), parses mixed date formats (`28 June 2025`, `28-06-2025`, `YYYY-MM-DD`), normalizes names and common typos (e.g., `Pyhton` → `Python`), and reports skipped malformed rows.
- **Embedded Analytics & Charts** *(Light & Dark theme aware)*:
  - Subject attendance bar chart with threshold-based coloring (green/amber/red) and dashed target line.
  - Sorted horizontal student attendance chart.
  - Chronological daily attendance trend line chart filterable by subject.
- **Target Rule & Recovery Calculator**: Computes how many consecutive classes a student **must attend** to reach the target (default `75%`), or how many they can **safely miss**, plus **risk classification** (`On Track` / `Watch` / `At Risk`) and recent **trend detection** (`Improving` / `Stable` / `Declining`).
- **Light & Dark Themes**: Toggle between crisp Light and Dark modes from the sidebar; persisted across sessions.
- **Privacy-First Demo Data**: Ships with anonymized synthetic data (`512` records, `16` fictional students, `4` subjects, `8` dates) seeded automatically on first launch.

---

## Evolution: Semester 1 → v2.0 Refactor

| Area | Original (Sem 1) | Refactored (v2.0) |
| --- | --- | --- |
| **Architecture** | Single 348-line script, GUI executed on import | Modular `app/` package (`models`, `analytics`, `storage`, `theme`, `ui`, `main`) |
| **Storage** | Headerless relative-path CSV, non-atomic writes, no UTF-8 | SQLite with `UNIQUE(date, subject, student)` constraint + atomic UTF-8 CSV import/export |
| **Class Status Logic** | Bug: overwrote subject percentage on each date | Aggregates across all dates with proper session counts |
| **Validation** | `"".split(',')` allowed blank names; unvalidated dates | Canonical ISO date parsing, name/subject normalization, duplicate & typo cleanup |
| **Marking Flow** | One shared radio status for all comma-separated students | Per-student Present / Absent / Late roster with overwrite confirmation |
| **UI & Charts** | `800x600` clipped layout, mixed `pack`/`place`, blocking `plt.show()` | Resizable sidebar layout, scrollable tables, Light/Dark themes, embedded Matplotlib charts |
| **Testing** | None | `14` unit & regression tests (`unittest` / `pytest` compatible) |
| **Privacy & Docs** | Real classmate names in CSV, no README/tests | Anonymized sample dataset, `README.md`, `LICENSE`, `.gitignore`, `requirements.txt` |

---

## Project Structure

```text
.
├── app/
│   ├── __init__.py          # Package metadata & version
│   ├── main.py              # Module entry point
│   ├── models.py            # Dataclasses & status constants
│   ├── analytics.py         # Pure validation, normalization, aggregation, recovery math
│   ├── storage.py           # SQLite repository & atomic CSV import/export
│   ├── theme.py             # Light/Dark color palettes & ttk styling
│   └── ui.py                # Desktop UI (Dashboard, Mark, Records, Analytics, Settings)
├── data/
│   └── sample_attendance.csv # Synthetic anonymized demo dataset (512 rows)
├── docs/
│   └── archive/             # Original Sem 1 project report (PPTX ignored from Git)
├── tests/
│   └── test_core.py         # Unit & regression test suite
├── run.py                   # Root launcher
├── requirements.txt         # Runtime dependencies
├── .gitignore
├── LICENSE
└── README.md
```

---

## Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/<your-username>/absent-busters.git
cd absent-busters
```

### 2. Install dependency
Only `matplotlib` is required beyond Python's standard library (`tkinter`, `sqlite3`, `csv`).
```bash
pip install -r requirements.txt
```

### 3. Run the application
```bash
python run.py
```
On first launch, a local SQLite database (`data/attendance.db`) is automatically created and seeded from `data/sample_attendance.csv`.

---

## Running Tests

Works out-of-the-box with Python's built-in `unittest` (or `pytest` if installed):

```bash
python -m unittest discover -s tests -v
```

---

## Importing Your Old Semester 1 CSV

1. Open **Records → Import CSV** (or **Settings → Import Legacy CSV**).
2. Select your original headerless CSV (`date,subject,student,status`).
3. Dates, casing, and common typos are automatically normalized, and a summary dialog reports imported, updated, and skipped rows.

---

## License

Released under the [MIT License](LICENSE).
