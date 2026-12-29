"""Modern Tkinter/ttk desktop interface for Absent Busters."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from app import __app_name__, __version__
from app.analytics import (
    calculate_class_status,
    calculate_daily_subject_trend,
    calculate_dashboard_kpis,
    calculate_student_summaries,
    normalize_date,
    normalize_subject,
    parse_student_list,
    today_iso,
)
from app.models import AttendanceRecord, VALID_STATUSES
from app.storage import AttendanceRepository, SAMPLE_CSV_PATH
from app.theme import Palette, apply_ttk_theme, get_palette


class AbsentBustersApp:
    """Main desktop application controller and view builder."""

    NAV_ITEMS: tuple[tuple[str, str], ...] = (
        ("dashboard", "Dashboard"),
        ("mark", "Mark Attendance"),
        ("records", "Records"),
        ("analytics", "Analytics"),
        ("settings", "Settings"),
    )

    def __init__(self, root: tk.Tk, repo: AttendanceRepository) -> None:
        self.root = root
        self.repo = repo
        self.palette: Palette = get_palette(self.repo.get_setting("theme", "light"))
        self.active_page: str = "dashboard"
        self.style = ttk.Style(self.root)

        # Dynamic state for Mark Attendance roster
        self._roster_vars: dict[str, tk.StringVar] = {}
        self._roster_rows_frame: tk.Frame | None = None
        self._roster_canvas: tk.Canvas | None = None

        # Sorting state for Records table
        self._sort_col: str = "date"
        self._sort_desc: bool = True

        # Keep references to matplotlib canvases for clean redraws
        self._dashboard_canvas: FigureCanvasTkAgg | None = None
        self._overview_canvas: FigureCanvasTkAgg | None = None
        self._trend_canvas: FigureCanvasTkAgg | None = None

        # Configure root window
        self.root.title(f"{__app_name__} — Attendance Tracker v{__version__}")
        self.root.geometry("1200x760")
        self.root.minsize(980, 650)

        self._build_shell()
        self.show_page("dashboard")

    # ------------------------------------------------------------------
    # Shell Layout (Sidebar + Main Content Area + Status Bar)
    # ------------------------------------------------------------------
    def _build_shell(self) -> None:
        for widget in self.root.winfo_children():
            widget.destroy()

        apply_ttk_theme(self.style, self.palette)
        self.root.configure(bg=self.palette.bg)

        self.root.grid_rowconfigure(0, weight=1)
        self.root.grid_rowconfigure(1, weight=0)
        self.root.grid_columnconfigure(0, weight=0)
        self.root.grid_columnconfigure(1, weight=1)

        # Sidebar
        self.sidebar = tk.Frame(self.root, bg=self.palette.sidebar_bg, width=228)
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky="ns")
        self.sidebar.grid_propagate(False)

        brand_frame = tk.Frame(self.sidebar, bg=self.palette.sidebar_bg)
        brand_frame.pack(fill="x", padx=20, pady=(24, 20))

        tk.Label(
            brand_frame,
            text="ABSENT",
            font=("Segoe UI", 16, "bold"),
            bg=self.palette.sidebar_bg,
            fg="#818CF8",
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            brand_frame,
            text="BUSTERS",
            font=("Segoe UI", 16, "bold"),
            bg=self.palette.sidebar_bg,
            fg=self.palette.sidebar_fg,
            anchor="w",
        ).pack(fill="x", pady=(0, 2))
        tk.Label(
            brand_frame,
            text="Attendance Tracker",
            font=("Segoe UI", 9),
            bg=self.palette.sidebar_bg,
            fg=self.palette.sidebar_muted,
            anchor="w",
        ).pack(fill="x")

        divider = tk.Frame(self.sidebar, bg="#1E293B", height=1)
        divider.pack(fill="x", padx=16, pady=(0, 14))

        self.nav_buttons: dict[str, tk.Button] = {}
        for key, label in self.NAV_ITEMS:
            btn = tk.Button(
                self.sidebar,
                text=f"  {label}",
                font=("Segoe UI", 10, "bold"),
                bg=self.palette.sidebar_bg,
                fg=self.palette.sidebar_muted,
                activebackground=self.palette.sidebar_active,
                activeforeground=self.palette.sidebar_fg,
                relief="flat",
                bd=0,
                anchor="w",
                padx=18,
                pady=11,
                cursor="hand2",
                command=lambda k=key: self.show_page(k),
            )
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[key] = btn

        # Footer info in sidebar
        footer = tk.Frame(self.sidebar, bg=self.palette.sidebar_bg)
        footer.pack(side="bottom", fill="x", padx=18, pady=18)

        theme_label = "Switch to Dark" if self.palette.name == "light" else "Switch to Light"
        tk.Button(
            footer,
            text=theme_label,
            font=("Segoe UI", 9, "bold"),
            bg=self.palette.sidebar_active,
            fg=self.palette.sidebar_fg,
            activebackground="#334155",
            activeforeground=self.palette.sidebar_fg,
            relief="flat",
            bd=0,
            pady=7,
            cursor="hand2",
            command=self.toggle_theme,
        ).pack(fill="x", pady=(0, 10))

        tk.Label(
            footer,
            text=f"v{__version__}  •  Target {self.repo.get_threshold():.0f}%",
            font=("Segoe UI", 8),
            bg=self.palette.sidebar_bg,
            fg=self.palette.sidebar_muted,
            anchor="w",
        ).pack(fill="x")

        # Main content container
        self.content = tk.Frame(self.root, bg=self.palette.bg)
        self.content.grid(row=0, column=1, sticky="nsew", padx=24, pady=20)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(1, weight=1)

        # Status bar
        self.status_var = tk.StringVar(value="Ready.")
        status_bar = tk.Frame(self.root, bg=self.palette.surface, height=28)
        status_bar.grid(row=1, column=1, sticky="ew")
        tk.Frame(status_bar, bg=self.palette.border, height=1).pack(fill="x")
        tk.Label(
            status_bar,
            textvariable=self.status_var,
            font=("Segoe UI", 9),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
            anchor="w",
            padx=20,
            pady=4,
        ).pack(fill="x")

    def set_status(self, message: str) -> None:
        self.status_var.set(message)

    def toggle_theme(self) -> None:
        new_theme = "dark" if self.palette.name == "light" else "light"
        self.repo.set_setting("theme", new_theme)
        self.palette = get_palette(new_theme)
        current = self.active_page
        self._build_shell()
        self.show_page(current)
        self.set_status(f"Switched to {new_theme.title()} mode.")

    def _clear_content(self) -> None:
        for canvas_attr in ("_dashboard_canvas", "_overview_canvas", "_trend_canvas"):
            canvas = getattr(self, canvas_attr)
            if canvas is not None:
                canvas.get_tk_widget().destroy()
                setattr(self, canvas_attr, None)
        for widget in self.content.winfo_children():
            widget.destroy()

    def _make_header(self, title: str, subtitle: str, right_widget_fn=None) -> tk.Frame:
        header = tk.Frame(self.content, bg=self.palette.bg)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 16))
        header.grid_columnconfigure(0, weight=1)

        left = tk.Frame(header, bg=self.palette.bg)
        left.grid(row=0, column=0, sticky="w")
        tk.Label(
            left,
            text=title,
            font=("Segoe UI", 20, "bold"),
            bg=self.palette.bg,
            fg=self.palette.fg,
        ).pack(anchor="w")
        tk.Label(
            left,
            text=subtitle,
            font=("Segoe UI", 10),
            bg=self.palette.bg,
            fg=self.palette.fg_muted,
        ).pack(anchor="w", pady=(2, 0))

        if right_widget_fn is not None:
            right = tk.Frame(header, bg=self.palette.bg)
            right.grid(row=0, column=1, sticky="e")
            right_widget_fn(right)
        return header

    def _make_card(self, parent: tk.Widget, padding: int = 16) -> tk.Frame:
        outer = tk.Frame(
            parent,
            bg=self.palette.surface,
            highlightbackground=self.palette.border,
            highlightthickness=1,
            bd=0,
        )
        inner = tk.Frame(outer, bg=self.palette.surface, padx=padding, pady=padding)
        inner.pack(fill="both", expand=True)
        outer._inner = inner  # type: ignore[attr-defined]
        return outer

    def show_page(self, page_key: str) -> None:
        self.active_page = page_key
        for key, btn in self.nav_buttons.items():
            if key == page_key:
                btn.configure(bg=self.palette.sidebar_active, fg=self.palette.sidebar_fg)
            else:
                btn.configure(bg=self.palette.sidebar_bg, fg=self.palette.sidebar_muted)

        self._clear_content()
        builders = {
            "dashboard": self._build_dashboard_page,
            "mark": self._build_mark_page,
            "records": self._build_records_page,
            "analytics": self._build_analytics_page,
            "settings": self._build_settings_page,
        }
        builders[page_key]()

    # ------------------------------------------------------------------
    # Page 1: Dashboard
    # ------------------------------------------------------------------
    def _build_dashboard_page(self) -> None:
        threshold = self.repo.get_threshold()
        records = self.repo.fetch_records()
        kpis = calculate_dashboard_kpis(records, threshold)

        def quick_buttons(parent: tk.Frame) -> None:
            ttk.Button(
                parent,
                text="+ Mark Attendance",
                style="Accent.TButton",
                command=lambda: self.show_page("mark"),
            ).pack(side="left", padx=(0, 8))
            ttk.Button(
                parent,
                text="View Analytics",
                style="Secondary.TButton",
                command=lambda: self.show_page("analytics"),
            ).pack(side="left")

        self._make_header(
            "Dashboard",
            f"Overview of class attendance across {kpis['unique_dates']} recorded session dates (target: {threshold:.0f}%).",
            right_widget_fn=quick_buttons,
        )

        body = tk.Frame(self.content, bg=self.palette.bg)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(1, weight=1)

        # KPI Cards Row
        kpi_row = tk.Frame(body, bg=self.palette.bg)
        kpi_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 16))
        for i in range(4):
            kpi_row.grid_columnconfigure(i, weight=1, uniform="kpi")

        overall_pct = float(kpis["overall_percentage"])  # type: ignore[arg-type]
        pct_color = self._threshold_color(overall_pct, threshold)
        cards_data = [
            ("Overall Attendance", f"{overall_pct:.1f}%", f"Top: {kpis['top_subject']}", pct_color),
            ("Total Records", str(kpis["total_records"]), f"{kpis['unique_subjects']} subjects tracked", self.palette.accent),
            ("Students Tracked", str(kpis["unique_students"]), f"Lowest: {kpis['lowest_subject']}", self.palette.fg),
            (
                "At-Risk Students",
                str(kpis["at_risk_count"]),
                f"{kpis['watch_count']} on watch (< {threshold:.0f}%)",
                self.palette.danger if int(kpis["at_risk_count"]) > 0 else self.palette.success,  # type: ignore[arg-type]
            ),
        ]
        for idx, (label, value, sub, color) in enumerate(cards_data):
            pad = (0, 10) if idx < 3 else (0, 0)
            card = self._make_card(kpi_row, padding=16)
            card.grid(row=0, column=idx, sticky="ew", padx=pad)
            inner = card._inner  # type: ignore[attr-defined]
            tk.Label(
                inner, text=label, font=("Segoe UI", 9, "bold"),
                bg=self.palette.surface, fg=self.palette.fg_muted, anchor="w",
            ).pack(fill="x")
            tk.Label(
                inner, text=value, font=("Segoe UI", 24, "bold"),
                bg=self.palette.surface, fg=color, anchor="w",
            ).pack(fill="x", pady=(4, 2))
            tk.Label(
                inner, text=sub, font=("Segoe UI", 8),
                bg=self.palette.surface, fg=self.palette.fg_muted, anchor="w",
            ).pack(fill="x")

        # Left panel: Subject Attendance chart
        chart_card = self._make_card(body, padding=14)
        chart_card.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        chart_inner = chart_card._inner  # type: ignore[attr-defined]
        tk.Label(
            chart_inner,
            text="Attendance by Subject",
            font=("Segoe UI", 12, "bold"),
            bg=self.palette.surface,
            fg=self.palette.fg,
            anchor="w",
        ).pack(fill="x", pady=(0, 8))

        subjects = calculate_class_status(records, threshold)
        fig = Figure(figsize=(5.6, 3.6), dpi=100, facecolor=self.palette.chart_bg)
        ax = fig.add_subplot(111)
        self._style_axes(ax)

        if not subjects:
            ax.text(
                0.5, 0.5,
                "No attendance records yet.\nClick '+ Mark Attendance' or load sample data in Settings.",
                ha="center", va="center", color=self.palette.fg_muted, fontsize=10,
                transform=ax.transAxes,
            )
            ax.set_xticks([])
            ax.set_yticks([])
        else:
            names = [s.subject for s in subjects]
            pcts = [s.percentage for s in subjects]
            x_pos = list(range(len(names)))
            colors = [self._threshold_color(p, threshold) for p in pcts]
            bars = ax.bar(x_pos, pcts, color=colors, width=0.58, zorder=3)
            ax.set_xticks(x_pos)
            ax.set_xticklabels(names, fontsize=8, rotation=15)
            ax.axhline(threshold, color=self.palette.danger, linestyle="--", linewidth=1.3, zorder=4, label=f"Target ({threshold:.0f}%)")
            ax.set_ylim(0, 112)
            ax.set_ylabel("Attendance (%)", color=self.palette.fg_muted, fontsize=9)
            ax.grid(axis="y", color=self.palette.chart_grid, linestyle="--", linewidth=0.8, zorder=0)
            ax.legend(frameon=False, fontsize=8, loc="upper right", labelcolor=self.palette.fg_muted)
            for bar, pct in zip(bars, pcts):
                ax.text(
                    bar.get_x() + bar.get_width() / 2,
                    bar.get_height() + 2,
                    f"{pct:.1f}%",
                    ha="center", va="bottom",
                    fontsize=8, fontweight="bold", color=self.palette.fg,
                )
        fig.tight_layout(pad=1.6)
        self._dashboard_canvas = FigureCanvasTkAgg(fig, master=chart_inner)
        self._dashboard_canvas.draw()
        self._dashboard_canvas.get_tk_widget().pack(fill="both", expand=True)

        # Right panel: Students Needing Attention
        risk_card = self._make_card(body, padding=14)
        risk_card.grid(row=1, column=1, sticky="nsew")
        risk_inner = risk_card._inner  # type: ignore[attr-defined]
        risk_inner.grid_rowconfigure(1, weight=1)
        risk_inner.grid_columnconfigure(0, weight=1)

        tk.Label(
            risk_inner,
            text=f"Students Below {threshold:.0f}% Target",
            font=("Segoe UI", 12, "bold"),
            bg=self.palette.surface,
            fg=self.palette.fg,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))

        cols = ("student", "pct", "risk", "need")
        tree = ttk.Treeview(risk_inner, columns=cols, show="headings", height=10)
        tree.heading("student", text="Student")
        tree.heading("pct", text="%")
        tree.heading("risk", text="Status")
        tree.heading("need", text="Need")
        tree.column("student", width=155, anchor="w")
        tree.column("pct", width=62, anchor="center")
        tree.column("risk", width=80, anchor="center")
        tree.column("need", width=62, anchor="center")

        tree.tag_configure("At Risk", foreground=self.palette.danger)
        tree.tag_configure("Watch", foreground=self.palette.warning)
        tree.tag_configure("ok", foreground=self.palette.success)

        students = calculate_student_summaries(records, threshold)
        flagged = sorted(
            [s for s in students if s.risk_level != "On Track"],
            key=lambda s: s.percentage,
        )
        if not students:
            tree.insert("", "end", values=("No records yet", "—", "—", "—"))
        elif not flagged:
            tree.insert("", "end", values=("All students on track!", "—", "Good", "0"), tags=("ok",))
        else:
            for s in flagged:
                need_text = "N/A" if s.classes_needed == -1 else f"+{s.classes_needed}"
                tree.insert(
                    "", "end",
                    values=(s.student, f"{s.percentage:.1f}%", s.risk_level, need_text),
                    tags=(s.risk_level,),
                )

        vsb = ttk.Scrollbar(risk_inner, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=1, column=0, sticky="nsew")
        vsb.grid(row=1, column=1, sticky="ns")

        tk.Label(
            risk_inner,
            text="'Need' = consecutive classes required to reach target.",
            font=("Segoe UI", 8),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
            anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.set_status(
            f"Loaded {kpis['total_records']} records across {kpis['unique_students']} students and {kpis['unique_subjects']} subjects."
        )

    # ------------------------------------------------------------------
    # Page 2: Mark Attendance (Per-student roster toggles!)
    # ------------------------------------------------------------------
    def _build_mark_page(self) -> None:
        self._make_header(
            "Mark Attendance",
            "Set status individually for each student in one pass. Dates normalize to ISO YYYY-MM-DD.",
        )

        body = tk.Frame(self.content, bg=self.palette.bg)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=1)

        # Controls Card
        ctrl_card = self._make_card(body, padding=16)
        ctrl_card.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        ctrl = ctrl_card._inner  # type: ignore[attr-defined]
        ctrl.grid_columnconfigure(1, weight=1)
        ctrl.grid_columnconfigure(3, weight=1)

        tk.Label(ctrl, text="Date (YYYY-MM-DD)", font=("Segoe UI", 9, "bold"), bg=self.palette.surface, fg=self.palette.fg_muted).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.mark_date_var = tk.StringVar(value=today_iso())
        ttk.Entry(ctrl, textvariable=self.mark_date_var, width=16).grid(row=0, column=1, sticky="ew", padx=(0, 16))

        tk.Label(ctrl, text="Subject", font=("Segoe UI", 9, "bold"), bg=self.palette.surface, fg=self.palette.fg_muted).grid(row=0, column=2, sticky="w", padx=(0, 8))
        existing_subjects = self.repo.list_subjects()
        self.mark_subject_var = tk.StringVar(value=existing_subjects[0] if existing_subjects else "")
        self.mark_subject_combo = ttk.Combobox(ctrl, textvariable=self.mark_subject_var, values=existing_subjects)
        self.mark_subject_combo.grid(row=0, column=3, sticky="ew", padx=(0, 12))

        ttk.Button(ctrl, text="Load Session", style="Secondary.TButton", command=self._load_existing_session).grid(row=0, column=4, sticky="e")

        # Add new students row
        tk.Label(ctrl, text="Add Student(s)", font=("Segoe UI", 9, "bold"), bg=self.palette.surface, fg=self.palette.fg_muted).grid(row=1, column=0, sticky="w", padx=(0, 8), pady=(12, 0))
        self.add_students_var = tk.StringVar()
        add_entry = ttk.Entry(ctrl, textvariable=self.add_students_var)
        add_entry.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(0, 10), pady=(12, 0))
        add_entry.bind("<Return>", lambda _e: self._add_students_to_roster())

        tk.Label(
            ctrl,
            text="Comma-separated (e.g., Priya Nair, Rohan Das)",
            font=("Segoe UI", 8),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
        ).grid(row=2, column=1, columnspan=2, sticky="w", pady=(3, 0))

        self.quick_status_var = tk.StringVar(value="Present")
        quick_frame = tk.Frame(ctrl, bg=self.palette.surface)
        quick_frame.grid(row=1, column=3, sticky="w", pady=(12, 0))
        ttk.Combobox(
            quick_frame, textvariable=self.quick_status_var, values=list(VALID_STATUSES), state="readonly", width=9
        ).pack(side="left", padx=(0, 8))
        ttk.Button(quick_frame, text="Add to Roster", style="Secondary.TButton", command=self._add_students_to_roster).pack(side="left")

        # Roster Card
        roster_card = self._make_card(body, padding=14)
        roster_card.grid(row=1, column=0, sticky="nsew")
        roster_inner = roster_card._inner  # type: ignore[attr-defined]
        roster_inner.grid_rowconfigure(1, weight=1)
        roster_inner.grid_columnconfigure(0, weight=1)

        toolbar = tk.Frame(roster_inner, bg=self.palette.surface)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        self.roster_count_var = tk.StringVar(value="")
        tk.Label(
            toolbar,
            textvariable=self.roster_count_var,
            font=("Segoe UI", 11, "bold"),
            bg=self.palette.surface,
            fg=self.palette.fg,
        ).pack(side="left")

        ttk.Button(toolbar, text="All Present", style="Secondary.TButton", command=lambda: self._set_all_roster("Present")).pack(side="right", padx=(6, 0))
        ttk.Button(toolbar, text="All Absent", style="Secondary.TButton", command=lambda: self._set_all_roster("Absent")).pack(side="right", padx=(6, 0))
        ttk.Button(toolbar, text="All Late", style="Secondary.TButton", command=lambda: self._set_all_roster("Late")).pack(side="right", padx=(6, 0))

        # Scrollable canvas for student radio rows
        canvas_wrap = tk.Frame(roster_inner, bg=self.palette.surface_alt, highlightbackground=self.palette.border, highlightthickness=1)
        canvas_wrap.grid(row=1, column=0, sticky="nsew")
        canvas_wrap.grid_rowconfigure(0, weight=1)
        canvas_wrap.grid_columnconfigure(0, weight=1)

        self._roster_canvas = tk.Canvas(canvas_wrap, bg=self.palette.surface, highlightthickness=0, bd=0)
        vsb = ttk.Scrollbar(canvas_wrap, orient="vertical", command=self._roster_canvas.yview)
        self._roster_canvas.configure(yscrollcommand=vsb.set)
        self._roster_canvas.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")

        self._roster_rows_frame = tk.Frame(self._roster_canvas, bg=self.palette.surface)
        win_id = self._roster_canvas.create_window((0, 0), window=self._roster_rows_frame, anchor="nw")
        self._roster_rows_frame.bind(
            "<Configure>",
            lambda _e: self._roster_canvas.configure(scrollregion=self._roster_canvas.bbox("all")) if self._roster_canvas else None,
        )
        self._roster_canvas.bind(
            "<Configure>",
            lambda e: self._roster_canvas.itemconfigure(win_id, width=e.width) if self._roster_canvas else None,
        )

        # Save bar
        save_bar = tk.Frame(roster_inner, bg=self.palette.surface)
        save_bar.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        ttk.Button(
            save_bar,
            text="Save Attendance",
            style="Accent.TButton",
            command=self._save_roster_attendance,
        ).pack(side="right")

        # Populate with known students
        self._roster_vars = {s: tk.StringVar(value="Present") for s in self.repo.list_students()}
        self._render_roster_rows()

    def _render_roster_rows(self) -> None:
        if self._roster_rows_frame is None:
            return
        for child in self._roster_rows_frame.winfo_children():
            child.destroy()

        students = sorted(self._roster_vars.keys(), key=str.lower)
        self.roster_count_var.set(f"Class Roster ({len(students)} students)")

        if not students:
            tk.Label(
                self._roster_rows_frame,
                text="No students in roster yet. Add student names above to start marking attendance.",
                font=("Segoe UI", 10),
                bg=self.palette.surface,
                fg=self.palette.fg_muted,
                pady=32,
            ).pack(fill="x")
            return

        for idx, student in enumerate(students):
            row_bg = self.palette.surface if idx % 2 == 0 else self.palette.surface_alt
            row = tk.Frame(self._roster_rows_frame, bg=row_bg, padx=14, pady=8)
            row.pack(fill="x")
            row.grid_columnconfigure(0, weight=1)

            tk.Label(
                row,
                text=student,
                font=("Segoe UI", 10, "bold"),
                bg=row_bg,
                fg=self.palette.fg,
                anchor="w",
            ).grid(row=0, column=0, sticky="w")

            var = self._roster_vars[student]
            btn_colors = {
                "Present": self.palette.success,
                "Absent": self.palette.danger,
                "Late": self.palette.warning,
            }
            for col_idx, status in enumerate(VALID_STATUSES, start=1):
                rb = tk.Radiobutton(
                    row,
                    text=status,
                    variable=var,
                    value=status,
                    font=("Segoe UI", 9, "bold"),
                    bg=row_bg,
                    fg=btn_colors[status],
                    activebackground=row_bg,
                    activeforeground=btn_colors[status],
                    selectcolor=self.palette.surface,
                    padx=10,
                    cursor="hand2",
                )
                rb.grid(row=0, column=col_idx, padx=6)

            remove_btn = tk.Button(
                row,
                text="Remove",
                font=("Segoe UI", 8),
                bg=row_bg,
                fg=self.palette.fg_muted,
                relief="flat",
                bd=0,
                cursor="hand2",
                command=lambda s=student: self._remove_from_roster_view(s),
            )
            remove_btn.grid(row=0, column=4, padx=(10, 0))

    def _remove_from_roster_view(self, student: str) -> None:
        self._roster_vars.pop(student, None)
        self._render_roster_rows()

    def _set_all_roster(self, status: str) -> None:
        for var in self._roster_vars.values():
            var.set(status)
        self.set_status(f"Set all {len(self._roster_vars)} students in roster to {status}.")

    def _add_students_to_roster(self) -> None:
        raw = self.add_students_var.get()
        names = parse_student_list(raw)
        if not names:
            messagebox.showwarning("Input Error", "Please enter at least one valid student name.")
            return
        status = self.quick_status_var.get()
        added = 0
        existing_lower = {k.lower() for k in self._roster_vars}
        for name in names:
            if name.lower() not in existing_lower:
                self._roster_vars[name] = tk.StringVar(value=status)
                existing_lower.add(name.lower())
                added += 1
        self.add_students_var.set("")
        self._render_roster_rows()
        self.set_status(f"Added {added} new student(s) to roster.")

    def _load_existing_session(self) -> None:
        try:
            iso_date = normalize_date(self.mark_date_var.get())
        except ValueError as exc:
            messagebox.showwarning("Invalid Date", str(exc))
            return
        subject = normalize_subject(self.mark_subject_var.get())
        if not subject:
            messagebox.showwarning("Invalid Subject", "Please enter or choose a subject.")
            return

        self.mark_date_var.set(iso_date)
        self.mark_subject_var.set(subject)
        session = self.repo.fetch_session_map(iso_date, subject)
        if not session:
            messagebox.showinfo("No Existing Session", f"No saved records found for {subject} on {iso_date}.")
            return
        for student, status in session.items():
            if student in self._roster_vars:
                self._roster_vars[student].set(status)
            else:
                self._roster_vars[student] = tk.StringVar(value=status)
        self._render_roster_rows()
        self.set_status(f"Loaded {len(session)} existing record(s) for {subject} on {iso_date}.")

    def _save_roster_attendance(self) -> None:
        try:
            iso_date = normalize_date(self.mark_date_var.get())
        except ValueError as exc:
            messagebox.showwarning("Invalid Date", str(exc))
            return

        subject = normalize_subject(self.mark_subject_var.get())
        if not subject:
            messagebox.showwarning("Input Error", "Please enter a valid subject name.")
            return
        if not self._roster_vars:
            messagebox.showwarning("Empty Roster", "Add at least one student before saving.")
            return

        self.mark_date_var.set(iso_date)
        self.mark_subject_var.set(subject)

        students = list(self._roster_vars.keys())
        existing = self.repo.find_existing_students(iso_date, subject, students)
        overwrite = True
        if existing:
            answer = messagebox.askyesnocancel(
                "Records Already Exist",
                f"{len(existing)} student(s) already have attendance saved for {subject} on {iso_date}.\n\n"
                "• Yes: Overwrite existing entries\n"
                "• No: Save only new students (skip existing)\n"
                "• Cancel: Abort",
            )
            if answer is None:
                return
            overwrite = answer

        records = [
            AttendanceRecord(date=iso_date, subject=subject, student=s, status=var.get())
            for s, var in self._roster_vars.items()
        ]
        inserted, updated = self.repo.upsert_records(records, overwrite=overwrite)
        subjects = self.repo.list_subjects()
        self.mark_subject_combo.configure(values=subjects)
        messagebox.showinfo(
            "Attendance Saved",
            f"Saved {subject} on {iso_date}.\n\nAdded: {inserted}\nUpdated: {updated}",
        )
        self.set_status(f"Saved {inserted} new and updated {updated} record(s) for {subject} ({iso_date}).")

    # ------------------------------------------------------------------
    # Page 3: Records (Search, Filter, Sort, Edit, Delete, CSV I/O)
    # ------------------------------------------------------------------
    def _build_records_page(self) -> None:
        def export_buttons(parent: tk.Frame) -> None:
            ttk.Button(parent, text="Import CSV", style="Secondary.TButton", command=self._import_csv_dialog).pack(side="left", padx=(0, 6))
            ttk.Button(parent, text="Export Records", style="Secondary.TButton", command=self._export_records_dialog).pack(side="left", padx=(0, 6))
            ttk.Button(parent, text="Export Summary", style="Accent.TButton", command=self._export_summary_dialog).pack(side="left")

        self._make_header(
            "Attendance Records",
            "Search by student, subject, or date. Edit or delete individual entries safely.",
            right_widget_fn=export_buttons,
        )

        body = tk.Frame(self.content, bg=self.palette.bg)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=1)

        # Filter bar
        filter_card = self._make_card(body, padding=12)
        filter_card.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        fc = filter_card._inner  # type: ignore[attr-defined]
        fc.grid_columnconfigure(0, weight=2)

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._refresh_records_table())
        search_entry = ttk.Entry(fc, textvariable=self.search_var)
        search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        search_entry.bind("<Return>", lambda _e: self._refresh_records_table())

        subjects = ["All Subjects", *self.repo.list_subjects()]
        self.filter_subject_var = tk.StringVar(value="All Subjects")
        subj_cb = ttk.Combobox(fc, textvariable=self.filter_subject_var, values=subjects, state="readonly", width=18)
        subj_cb.grid(row=0, column=1, padx=(0, 8))
        subj_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_records_table())

        statuses = ["All Statuses", *VALID_STATUSES]
        self.filter_status_var = tk.StringVar(value="All Statuses")
        stat_cb = ttk.Combobox(fc, textvariable=self.filter_status_var, values=statuses, state="readonly", width=14)
        stat_cb.grid(row=0, column=2, padx=(0, 8))
        stat_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_records_table())

        ttk.Button(fc, text="Clear Filters", style="Secondary.TButton", command=self._clear_record_filters).grid(row=0, column=3)

        tk.Label(
            fc,
            text="Search matches student name, subject, or date (YYYY-MM-DD).",
            font=("Segoe UI", 8),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))

        # Table Card
        table_card = self._make_card(body, padding=12)
        table_card.grid(row=1, column=0, sticky="nsew")
        tc = table_card._inner  # type: ignore[attr-defined]
        tc.grid_rowconfigure(0, weight=1)
        tc.grid_columnconfigure(0, weight=1)

        cols = ("date", "subject", "student", "status")
        self.records_tree = ttk.Treeview(tc, columns=cols, show="headings", selectmode="extended")
        headings = [("date", "Date", 125), ("subject", "Subject", 180), ("student", "Student", 220), ("status", "Status", 110)]
        for col_id, label, width in headings:
            self.records_tree.heading(col_id, text=label, command=lambda c=col_id: self._sort_records_by(c))
            self.records_tree.column(col_id, width=width, anchor="w" if col_id in ("subject", "student") else "center")

        self.records_tree.tag_configure("Present", foreground=self.palette.success)
        self.records_tree.tag_configure("Late", foreground=self.palette.warning)
        self.records_tree.tag_configure("Absent", foreground=self.palette.danger)
        self.records_tree.bind("<Double-1>", lambda _e: self._edit_selected_record())

        vsb = ttk.Scrollbar(tc, orient="vertical", command=self.records_tree.yview)
        hsb = ttk.Scrollbar(tc, orient="horizontal", command=self.records_tree.xview)
        self.records_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.records_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")

        # Bottom action bar
        action_bar = tk.Frame(tc, bg=self.palette.surface)
        action_bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.records_count_var = tk.StringVar(value="")
        tk.Label(action_bar, textvariable=self.records_count_var, font=("Segoe UI", 9), bg=self.palette.surface, fg=self.palette.fg_muted).pack(side="left")

        ttk.Button(action_bar, text="Delete Selected", style="Danger.TButton", command=self._delete_selected_records).pack(side="right", padx=(8, 0))
        ttk.Button(action_bar, text="Edit Status", style="Secondary.TButton", command=self._edit_selected_record).pack(side="right")

        self._record_map: dict[str, AttendanceRecord] = {}
        self._refresh_records_table()

    def _clear_record_filters(self) -> None:
        self.search_var.set("")
        self.filter_subject_var.set("All Subjects")
        self.filter_status_var.set("All Statuses")
        self._refresh_records_table()

    def _sort_records_by(self, col: str) -> None:
        if self._sort_col == col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = col == "date"
        self._refresh_records_table()

    def _refresh_records_table(self) -> None:
        records = self.repo.fetch_records(
            search_query=self.search_var.get(),
            subject_filter=self.filter_subject_var.get(),
            status_filter=self.filter_status_var.get(),
        )
        records.sort(key=lambda r: getattr(r, self._sort_col).lower(), reverse=self._sort_desc)

        for item in self.records_tree.get_children():
            self.records_tree.delete(item)
        self._record_map.clear()

        for rec in records:
            iid = str(rec.record_id)
            self.records_tree.insert("", "end", iid=iid, values=(rec.date, rec.subject, rec.student, rec.status), tags=(rec.status,))
            self._record_map[iid] = rec

        self.records_count_var.set(f"Showing {len(records)} record(s) — double-click a row to edit status")
        self.set_status(f"Records view showing {len(records)} matching row(s).")

    def _edit_selected_record(self) -> None:
        selection = self.records_tree.selection()
        if not selection:
            messagebox.showinfo("Select Record", "Please select a record to edit.")
            return
        rec = self._record_map[selection[0]]

        dlg = tk.Toplevel(self.root)
        dlg.title("Edit Attendance Status")
        dlg.configure(bg=self.palette.surface)
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()

        frame = tk.Frame(dlg, bg=self.palette.surface, padx=22, pady=18)
        frame.pack(fill="both", expand=True)

        tk.Label(frame, text=f"{rec.student}", font=("Segoe UI", 12, "bold"), bg=self.palette.surface, fg=self.palette.fg).pack(anchor="w")
        tk.Label(frame, text=f"{rec.subject}  •  {rec.date}", font=("Segoe UI", 9), bg=self.palette.surface, fg=self.palette.fg_muted).pack(anchor="w", pady=(2, 12))

        status_var = tk.StringVar(value=rec.status)
        cb = ttk.Combobox(frame, textvariable=status_var, values=list(VALID_STATUSES), state="readonly", width=18)
        cb.pack(fill="x", pady=(0, 16))

        def save_edit() -> None:
            if rec.record_id is None:
                return
            self.repo.update_record_status(rec.record_id, status_var.get())
            dlg.destroy()
            self._refresh_records_table()
            self.set_status(f"Updated {rec.student} ({rec.subject}, {rec.date}) to {status_var.get()}.")

        btns = tk.Frame(frame, bg=self.palette.surface)
        btns.pack(fill="x")
        ttk.Button(btns, text="Save", style="Accent.TButton", command=save_edit).pack(side="right", padx=(6, 0))
        ttk.Button(btns, text="Cancel", style="Secondary.TButton", command=dlg.destroy).pack(side="right")

    def _delete_selected_records(self) -> None:
        selection = self.records_tree.selection()
        if not selection:
            messagebox.showinfo("Select Records", "Please select one or more rows to delete.")
            return
        if not messagebox.askyesno("Confirm Delete", f"Permanently delete {len(selection)} selected record(s)?"):
            return
        ids = [int(self._record_map[iid].record_id) for iid in selection if self._record_map[iid].record_id is not None]
        deleted = self.repo.delete_records(ids)
        self._refresh_records_table()
        self.set_status(f"Deleted {deleted} record(s).")

    def _import_csv_dialog(self) -> None:
        path = filedialog.askopenfilename(
            title="Import Attendance CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            result = self.repo.import_csv(path, overwrite=True)
        except Exception as exc:
            messagebox.showerror("Import Failed", str(exc))
            return

        msg = f"Imported: {result.imported}\nUpdated: {result.updated}\nSkipped malformed rows: {result.skipped_rows}"
        if result.warnings:
            preview = "\n".join(result.warnings[:6])
            msg += f"\n\nWarnings:\n{preview}"
            if len(result.warnings) > 6:
                msg += f"\n...and {len(result.warnings) - 6} more."
        messagebox.showinfo("CSV Import Complete", msg)
        self.show_page(self.active_page)

    def _export_records_dialog(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export Attendance Records",
            defaultextension=".csv",
            initialfile="absent_busters_records.csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not path:
            return
        records = self.repo.fetch_records(
            search_query=self.search_var.get(),
            subject_filter=self.filter_subject_var.get(),
            status_filter=self.filter_status_var.get(),
        )
        self.repo.export_csv(path, records)
        messagebox.showinfo("Export Complete", f"Exported {len(records)} record(s) to:\n{path}")
        self.set_status(f"Exported {len(records)} record(s) to {Path(path).name}.")

    def _export_summary_dialog(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export Attendance Summary Report",
            defaultextension=".csv",
            initialfile="absent_busters_summary.csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not path:
            return
        self.repo.export_summary_csv(path)
        messagebox.showinfo("Report Exported", f"Summary report saved to:\n{path}")
        self.set_status(f"Exported summary report to {Path(path).name}.")

    # ------------------------------------------------------------------
    # Page 4: Analytics (Embedded Matplotlib + 75% Recovery Calculator)
    # ------------------------------------------------------------------
    def _build_analytics_page(self) -> None:
        threshold = self.repo.get_threshold()
        self._make_header(
            "Analytics & Insights",
            f"Visual breakdown, chronological trend, and {threshold:.0f}% rule recovery calculator.",
        )

        notebook = ttk.Notebook(self.content)
        notebook.grid(row=1, column=0, sticky="nsew")

        # Tab 1: Overview Bar Charts
        overview_tab = tk.Frame(notebook, bg=self.palette.surface, padx=12, pady=12)
        notebook.add(overview_tab, text="  Overview Charts  ")
        self._populate_overview_charts(overview_tab, threshold)

        # Tab 2: Trend Over Time
        trend_tab = tk.Frame(notebook, bg=self.palette.surface, padx=12, pady=12)
        notebook.add(trend_tab, text="  Trend Over Time  ")
        self._populate_trend_tab(trend_tab, threshold)

        # Tab 3: 75% Rule & Recovery Calculator
        recovery_tab = tk.Frame(notebook, bg=self.palette.surface, padx=12, pady=12)
        notebook.add(recovery_tab, text="  Target Recovery Plan  ")
        self._populate_recovery_tab(recovery_tab, threshold)

    def _populate_overview_charts(self, parent: tk.Frame, threshold: float) -> None:
        records = self.repo.fetch_records()
        subjects = calculate_class_status(records, threshold)
        students = sorted(calculate_student_summaries(records, threshold), key=lambda s: s.percentage)

        fig = Figure(figsize=(10.5, 4.9), dpi=100, facecolor=self.palette.chart_bg)
        if not records:
            ax = fig.add_subplot(111)
            self._style_axes(ax)
            ax.text(
                0.5, 0.5,
                "No attendance data available yet.\nAdd records or load sample data from Settings.",
                ha="center", va="center", fontsize=12, color=self.palette.fg_muted,
                transform=ax.transAxes,
            )
            ax.set_xticks([])
            ax.set_yticks([])
        else:
            ax1 = fig.add_subplot(121)
            self._style_axes(ax1)
            s_names = [s.subject for s in subjects]
            s_pcts = [s.percentage for s in subjects]
            s_x = list(range(len(s_names)))
            s_colors = [self._threshold_color(p, threshold) for p in s_pcts]
            bars1 = ax1.bar(s_x, s_pcts, color=s_colors, width=0.58, zorder=3)
            ax1.set_xticks(s_x)
            ax1.set_xticklabels(s_names, rotation=20, fontsize=8)
            ax1.axhline(threshold, color=self.palette.danger, linestyle="--", linewidth=1.2, zorder=4)
            ax1.set_title("Attendance by Subject", fontsize=11, fontweight="bold", color=self.palette.fg, pad=10)
            ax1.set_ylabel("Percentage (%)", fontsize=9, color=self.palette.fg_muted)
            ax1.set_ylim(0, 112)
            ax1.grid(axis="y", color=self.palette.chart_grid, linestyle="--", linewidth=0.8, zorder=0)
            for bar, pct in zip(bars1, s_pcts):
                ax1.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2, f"{pct:.1f}%", ha="center", va="bottom", fontsize=8, fontweight="bold", color=self.palette.fg)

            ax2 = fig.add_subplot(122)
            self._style_axes(ax2)
            st_names = [s.student for s in students]
            st_pcts = [s.percentage for s in students]
            st_colors = [self._threshold_color(p, threshold) for p in st_pcts]
            y_pos = list(range(len(st_names)))
            bars2 = ax2.barh(y_pos, st_pcts, color=st_colors, height=0.68, zorder=3)
            ax2.axvline(threshold, color=self.palette.danger, linestyle="--", linewidth=1.2, zorder=4, label=f"Target {threshold:.0f}%")
            ax2.set_yticks(y_pos)
            ax2.set_yticklabels(st_names, fontsize=8)
            ax2.set_xlim(0, 114)
            ax2.set_xlabel("Percentage (%)", fontsize=9, color=self.palette.fg_muted)
            ax2.set_title("Attendance by Student (Sorted)", fontsize=11, fontweight="bold", color=self.palette.fg, pad=10)
            ax2.grid(axis="x", color=self.palette.chart_grid, linestyle="--", linewidth=0.8, zorder=0)
            ax2.legend(frameon=False, fontsize=8, loc="lower right", labelcolor=self.palette.fg_muted)
            for bar, pct in zip(bars2, st_pcts):
                ax2.text(bar.get_width() + 1.5, bar.get_y() + bar.get_height() / 2, f"{pct:.0f}%", va="center", fontsize=7.5, color=self.palette.fg)

        fig.tight_layout(pad=2.2)
        self._overview_canvas = FigureCanvasTkAgg(fig, master=parent)
        self._overview_canvas.draw()
        self._overview_canvas.get_tk_widget().pack(fill="both", expand=True)

    def _populate_trend_tab(self, parent: tk.Frame, threshold: float) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        top = tk.Frame(parent, bg=self.palette.surface)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(top, text="Filter Subject:", font=("Segoe UI", 9, "bold"), bg=self.palette.surface, fg=self.palette.fg_muted).pack(side="left", padx=(0, 8))

        subjects = ["All Subjects", *self.repo.list_subjects()]
        trend_subject_var = tk.StringVar(value="All Subjects")
        cb = ttk.Combobox(top, textvariable=trend_subject_var, values=subjects, state="readonly", width=22)
        cb.pack(side="left")

        chart_host = tk.Frame(parent, bg=self.palette.surface)
        chart_host.grid(row=1, column=0, sticky="nsew")

        def render_trend(_evt=None) -> None:
            if self._trend_canvas is not None:
                self._trend_canvas.get_tk_widget().destroy()
                self._trend_canvas = None
            records = self.repo.fetch_records()
            dates, pcts = calculate_daily_subject_trend(records, trend_subject_var.get())

            fig = Figure(figsize=(10.2, 4.4), dpi=100, facecolor=self.palette.chart_bg)
            ax = fig.add_subplot(111)
            self._style_axes(ax)
            if not dates:
                ax.text(0.5, 0.5, "No data available for this selection.", ha="center", va="center", color=self.palette.fg_muted, fontsize=11, transform=ax.transAxes)
                ax.set_xticks([])
                ax.set_yticks([])
            else:
                x_pos = list(range(len(dates)))
                ax.plot(x_pos, pcts, color=self.palette.accent, marker="o", linewidth=2.3, markersize=6, zorder=4, label="Daily Attendance")
                ax.fill_between(x_pos, pcts, 0, color=self.palette.accent, alpha=0.10, zorder=2)
                ax.axhline(threshold, color=self.palette.danger, linestyle="--", linewidth=1.3, zorder=3, label=f"Target ({threshold:.0f}%)")
                ax.set_xticks(x_pos)
                ax.set_xticklabels(dates, rotation=25, fontsize=8)
                ax.set_ylim(0, 112)
                ax.set_ylabel("Attendance (%)", fontsize=9, color=self.palette.fg_muted)
                ax.set_title(f"Daily Attendance Trend — {trend_subject_var.get()}", fontsize=11, fontweight="bold", color=self.palette.fg, pad=10)
                ax.grid(axis="y", color=self.palette.chart_grid, linestyle="--", linewidth=0.8, zorder=0)
                ax.legend(frameon=False, fontsize=8.5, labelcolor=self.palette.fg_muted)
                for x, y in zip(x_pos, pcts):
                    ax.text(x, y + 2.5, f"{y:.0f}%", ha="center", fontsize=8, color=self.palette.fg)

            fig.tight_layout(pad=2.0)
            self._trend_canvas = FigureCanvasTkAgg(fig, master=chart_host)
            self._trend_canvas.draw()
            self._trend_canvas.get_tk_widget().pack(fill="both", expand=True)

        cb.bind("<<ComboboxSelected>>", render_trend)
        render_trend()

    def _populate_recovery_tab(self, parent: tk.Frame, threshold: float) -> None:
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)

        top = tk.Frame(parent, bg=self.palette.surface)
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        tk.Label(top, text="Subject:", font=("Segoe UI", 9, "bold"), bg=self.palette.surface, fg=self.palette.fg_muted).pack(side="left", padx=(0, 8))
        subjects = ["All Subjects", *self.repo.list_subjects()]
        subj_var = tk.StringVar(value="All Subjects")
        cb = ttk.Combobox(top, textvariable=subj_var, values=subjects, state="readonly", width=22)
        cb.pack(side="left")
        tk.Label(
            top,
            text=f"  'Late' counts as attended. Target = {threshold:.0f}%.",
            font=("Segoe UI", 8),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
        ).pack(side="left", padx=(12, 0))

        cols = ("student", "present", "late", "absent", "total", "pct", "risk", "need", "miss", "trend")
        tree = ttk.Treeview(parent, columns=cols, show="headings")
        specs = [
            ("student", "Student", 160, "w"),
            ("present", "P", 45, "center"),
            ("late", "L", 45, "center"),
            ("absent", "A", 45, "center"),
            ("total", "Total", 55, "center"),
            ("pct", "Rate", 75, "center"),
            ("risk", "Risk Level", 90, "center"),
            ("need", "Must Attend", 90, "center"),
            ("miss", "Safe to Miss", 90, "center"),
            ("trend", "Trend", 90, "center"),
        ]
        for cid, label, width, anchor in specs:
            tree.heading(cid, text=label)
            tree.column(cid, width=width, anchor=anchor)

        tree.tag_configure("On Track", foreground=self.palette.success)
        tree.tag_configure("Watch", foreground=self.palette.warning)
        tree.tag_configure("At Risk", foreground=self.palette.danger)

        vsb = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=1, column=0, sticky="nsew")
        vsb.grid(row=1, column=1, sticky="ns")

        def refresh_recovery(_evt=None) -> None:
            for item in tree.get_children():
                tree.delete(item)
            summaries = calculate_student_summaries(self.repo.fetch_records(), threshold, subj_var.get())
            summaries.sort(key=lambda s: s.percentage)
            for s in summaries:
                need_lbl = "N/A" if s.classes_needed == -1 else (f"+{s.classes_needed}" if s.classes_needed > 0 else "0")
                tree.insert(
                    "", "end",
                    values=(
                        s.student, s.present, s.late, s.absent, s.total,
                        f"{s.percentage:.1f}%", s.risk_level, need_lbl, s.safe_to_miss, s.trend,
                    ),
                    tags=(s.risk_level,),
                )

        cb.bind("<<ComboboxSelected>>", refresh_recovery)
        refresh_recovery()

    # ------------------------------------------------------------------
    # Page 5: Settings & Data Management
    # ------------------------------------------------------------------
    def _build_settings_page(self) -> None:
        self._make_header(
            "Settings & Data",
            "Configure attendance threshold, appearance, and manage your local SQLite database.",
        )

        body = tk.Frame(self.content, bg=self.palette.bg)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)

        # Preferences Card
        pref_card = self._make_card(body, padding=20)
        pref_card.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        pf = pref_card._inner  # type: ignore[attr-defined]

        tk.Label(pf, text="Preferences", font=("Segoe UI", 13, "bold"), bg=self.palette.surface, fg=self.palette.fg).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 12))

        tk.Label(pf, text="Attendance Target Threshold (%)", font=("Segoe UI", 10), bg=self.palette.surface, fg=self.palette.fg).grid(row=1, column=0, sticky="w", padx=(0, 16))
        self.threshold_var = tk.StringVar(value=f"{self.repo.get_threshold():.0f}")
        ttk.Entry(pf, textvariable=self.threshold_var, width=10).grid(row=1, column=1, sticky="w", padx=(0, 10))
        ttk.Button(pf, text="Save Threshold", style="Accent.TButton", command=self._save_threshold).grid(row=1, column=2, sticky="w")

        tk.Label(pf, text="Appearance Theme", font=("Segoe UI", 10), bg=self.palette.surface, fg=self.palette.fg).grid(row=2, column=0, sticky="w", pady=(14, 0))
        ttk.Button(
            pf,
            text=f"Switch to {'Dark' if self.palette.name == 'light' else 'Light'} Mode",
            style="Secondary.TButton",
            command=self.toggle_theme,
        ).grid(row=2, column=1, columnspan=2, sticky="w", pady=(14, 0))

        # Database Card
        db_card = self._make_card(body, padding=20)
        db_card.grid(row=1, column=0, sticky="ew")
        df = db_card._inner  # type: ignore[attr-defined]

        tk.Label(df, text="Database & Sample Data", font=("Segoe UI", 13, "bold"), bg=self.palette.surface, fg=self.palette.fg).pack(anchor="w", pady=(0, 6))
        tk.Label(
            df,
            text=f"SQLite Path: {self.repo.db_path}",
            font=("Segoe UI", 9),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
        ).pack(anchor="w")
        tk.Label(
            df,
            text=f"Total stored records: {self.repo.count_records()}",
            font=("Segoe UI", 9),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
        ).pack(anchor="w", pady=(2, 16))

        btn_row = tk.Frame(df, bg=self.palette.surface)
        btn_row.pack(anchor="w")
        ttk.Button(btn_row, text="Load Sample Dataset", style="Success.TButton", command=self._load_sample_data).pack(side="left", padx=(0, 10))
        ttk.Button(btn_row, text="Import Legacy CSV", style="Secondary.TButton", command=self._import_csv_dialog).pack(side="left", padx=(0, 10))
        ttk.Button(btn_row, text="Clear All Records", style="Danger.TButton", command=self._clear_all_data).pack(side="left")

        tk.Label(
            df,
            text="Legacy headerless CSV files (date, subject, student, status) are automatically normalized on import.",
            font=("Segoe UI", 8),
            bg=self.palette.surface,
            fg=self.palette.fg_muted,
        ).pack(anchor="w", pady=(12, 0))

    def _save_threshold(self) -> None:
        try:
            val = float(self.threshold_var.get())
            if not (1.0 <= val <= 100.0):
                raise ValueError
        except ValueError:
            messagebox.showwarning("Invalid Threshold", "Enter a number between 1 and 100.")
            return
        self.repo.set_threshold(val)
        messagebox.showinfo("Saved", f"Attendance target threshold updated to {val:.0f}%.")
        self.show_page("settings")

    def _load_sample_data(self) -> None:
        if not SAMPLE_CSV_PATH.exists():
            messagebox.showerror("Missing Sample File", f"Sample dataset not found:\n{SAMPLE_CSV_PATH}")
            return
        result = self.repo.import_csv(SAMPLE_CSV_PATH, overwrite=True)
        messagebox.showinfo(
            "Sample Data Loaded",
            f"Loaded {result.imported} new and updated {result.updated} record(s) from anonymized sample data.",
        )
        self.show_page("dashboard")

    def _clear_all_data(self) -> None:
        if not messagebox.askyesno("Clear All Records", "This will delete ALL stored attendance records. Continue?"):
            return
        if not messagebox.askyesno("Final Confirmation", "Are you completely sure? Consider exporting a CSV backup first."):
            return
        self.repo.clear_all_records()
        messagebox.showinfo("Cleared", "All attendance records have been removed.")
        self.show_page("dashboard")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _threshold_color(self, percentage: float, threshold: float) -> str:
        if percentage >= threshold:
            return self.palette.success
        if percentage >= max(0.0, threshold - 10.0):
            return self.palette.warning
        return self.palette.danger

    def _style_axes(self, ax) -> None:
        ax.set_facecolor(self.palette.chart_bg)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
        for spine in ("left", "bottom"):
            ax.spines[spine].set_color(self.palette.border)
        ax.tick_params(colors=self.palette.fg_muted)


def launch_app(db_path: Path | str | None = None, seed_if_empty: bool = True) -> None:
    """Initialize repository, seed sample data on first run, and launch Tkinter app."""
    repo = AttendanceRepository(db_path=db_path)
    if seed_if_empty:
        repo.seed_sample_data_if_empty()
    root = tk.Tk()
    AbsentBustersApp(root, repo)
    root.mainloop()
