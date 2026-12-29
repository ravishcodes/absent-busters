"""Modern Light and Dark visual themes for Absent Busters (pure Tkinter/ttk)."""

from __future__ import annotations

from dataclasses import dataclass
from tkinter import ttk


@dataclass(frozen=True)
class Palette:
    """Color tokens for a cohesive UI and embedded Matplotlib charts."""

    name: str
    bg: str
    sidebar_bg: str
    sidebar_active: str
    sidebar_fg: str
    sidebar_muted: str
    surface: str
    surface_alt: str
    border: str
    fg: str
    fg_muted: str
    accent: str
    accent_hover: str
    accent_fg: str
    success: str
    warning: str
    danger: str
    neutral_btn: str
    neutral_btn_hover: str
    chart_bg: str
    chart_grid: str
    tree_selected: str


LIGHT_PALETTE = Palette(
    name="light",
    bg="#F4F6FB",
    sidebar_bg="#0F172A",
    sidebar_active="#1E293B",
    sidebar_fg="#F8FAFC",
    sidebar_muted="#94A3B8",
    surface="#FFFFFF",
    surface_alt="#F8FAFC",
    border="#E2E8F0",
    fg="#0F172A",
    fg_muted="#64748B",
    accent="#4F46E5",
    accent_hover="#4338CA",
    accent_fg="#FFFFFF",
    success="#10B981",
    warning="#F59E0B",
    danger="#EF4444",
    neutral_btn="#E2E8F0",
    neutral_btn_hover="#CBD5E1",
    chart_bg="#FFFFFF",
    chart_grid="#E2E8F0",
    tree_selected="#E0E7FF",
)

DARK_PALETTE = Palette(
    name="dark",
    bg="#0B1120",
    sidebar_bg="#060B16",
    sidebar_active="#1E293B",
    sidebar_fg="#F8FAFC",
    sidebar_muted="#94A3B8",
    surface="#111827",
    surface_alt="#1F2937",
    border="#1F2937",
    fg="#F1F5F9",
    fg_muted="#94A3B8",
    accent="#6366F1",
    accent_hover="#818CF8",
    accent_fg="#FFFFFF",
    success="#34D399",
    warning="#FBBF24",
    danger="#F87171",
    neutral_btn="#1F2937",
    neutral_btn_hover="#374151",
    chart_bg="#111827",
    chart_grid="#1F2937",
    tree_selected="#312E81",
)

PALETTES: dict[str, Palette] = {
    "light": LIGHT_PALETTE,
    "dark": DARK_PALETTE,
}


def get_palette(name: str) -> Palette:
    return PALETTES.get(name.lower(), LIGHT_PALETTE)


def apply_ttk_theme(style: ttk.Style, palette: Palette) -> None:
    """Configure clean flat ttk widget styles for the chosen palette."""
    style.theme_use("clam")

    base_font = ("Segoe UI", 10)
    bold_font = ("Segoe UI", 10, "bold")
    heading_font = ("Segoe UI", 9, "bold")

    style.configure(".", background=palette.bg, foreground=palette.fg, font=base_font)
    style.configure("TFrame", background=palette.bg)
    style.configure("Card.TFrame", background=palette.surface)
    style.configure("TLabel", background=palette.bg, foreground=palette.fg, font=base_font)
    style.configure("Card.TLabel", background=palette.surface, foreground=palette.fg, font=base_font)
    style.configure("Muted.TLabel", background=palette.bg, foreground=palette.fg_muted, font=("Segoe UI", 9))
    style.configure("CardMuted.TLabel", background=palette.surface, foreground=palette.fg_muted, font=("Segoe UI", 9))

    style.configure(
        "Accent.TButton",
        background=palette.accent,
        foreground=palette.accent_fg,
        borderwidth=0,
        focusthickness=0,
        padding=(14, 8),
        font=bold_font,
    )
    style.map(
        "Accent.TButton",
        background=[("active", palette.accent_hover), ("pressed", palette.accent_hover)],
    )

    style.configure(
        "Secondary.TButton",
        background=palette.neutral_btn,
        foreground=palette.fg,
        borderwidth=0,
        padding=(12, 7),
        font=base_font,
    )
    style.map(
        "Secondary.TButton",
        background=[("active", palette.neutral_btn_hover)],
    )

    style.configure(
        "Danger.TButton",
        background=palette.danger,
        foreground="#FFFFFF",
        borderwidth=0,
        padding=(12, 7),
        font=bold_font,
    )
    style.map("Danger.TButton", background=[("active", "#DC2626")])

    style.configure(
        "Success.TButton",
        background=palette.success,
        foreground="#FFFFFF",
        borderwidth=0,
        padding=(12, 7),
        font=bold_font,
    )
    style.map("Success.TButton", background=[("active", "#059669")])

    style.configure(
        "TEntry",
        fieldbackground=palette.surface_alt,
        foreground=palette.fg,
        bordercolor=palette.border,
        insertcolor=palette.fg,
        padding=6,
    )
    style.configure(
        "TCombobox",
        fieldbackground=palette.surface_alt,
        background=palette.surface_alt,
        foreground=palette.fg,
        bordercolor=palette.border,
        arrowcolor=palette.fg,
        padding=5,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", palette.surface_alt)],
        foreground=[("readonly", palette.fg)],
        selectbackground=[("readonly", palette.surface_alt)],
        selectforeground=[("readonly", palette.fg)],
    )

    style.configure(
        "Treeview",
        background=palette.surface,
        fieldbackground=palette.surface,
        foreground=palette.fg,
        bordercolor=palette.border,
        borderwidth=0,
        rowheight=30,
        font=base_font,
    )
    style.configure(
        "Treeview.Heading",
        background=palette.surface_alt,
        foreground=palette.fg_muted,
        bordercolor=palette.border,
        relief="flat",
        padding=(8, 7),
        font=heading_font,
    )
    style.map(
        "Treeview",
        background=[("selected", palette.tree_selected)],
        foreground=[("selected", palette.fg)],
    )
    style.map(
        "Treeview.Heading",
        background=[("active", palette.neutral_btn)],
    )

    style.configure(
        "TNotebook",
        background=palette.bg,
        borderwidth=0,
    )
    style.configure(
        "TNotebook.Tab",
        background=palette.surface_alt,
        foreground=palette.fg_muted,
        padding=(14, 7),
        font=bold_font,
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", palette.surface)],
        foreground=[("selected", palette.accent)],
    )

    style.configure(
        "Vertical.TScrollbar",
        background=palette.neutral_btn,
        troughcolor=palette.surface_alt,
        borderwidth=0,
        arrowsize=12,
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=palette.neutral_btn,
        troughcolor=palette.surface_alt,
        borderwidth=0,
        arrowsize=12,
    )
