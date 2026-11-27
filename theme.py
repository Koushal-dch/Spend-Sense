"""
theme.py - colours and fonts. Change a colour here and the whole app follows.

Two spaces have two accent colours so the user always knows where they are:
    My Personal Space -> indigo        My Circle -> teal
"""
from tkinter import font as tkfont

THEMES = {
    "light": {
        "bg": "#F6F7FB", "card": "#FFFFFF", "border": "#E9EBF2",
        "text": "#111827", "muted": "#6B7280", "faint": "#9CA3AF",
        "track": "#E8EAF1", "soft": "#F1F3F9", "soft_hover": "#E6E9F3",
        "select": "#EEF0F8",
        "green": "#16A34A", "yellow": "#F59E0B", "red": "#DC2626",
        "personal": "#4F46E5", "personal_hover": "#4338CA",
        "circle": "#0D9488", "circle_hover": "#0F766E",
    },
    "dark": {
        "bg": "#0E1018", "card": "#171A26", "border": "#242838",
        "text": "#ECEDF3", "muted": "#9AA0B4", "faint": "#6B7188",
        "track": "#262B3D", "soft": "#20243A", "soft_hover": "#2A2F49",
        "select": "#2A2F49",
        "green": "#34D399", "yellow": "#FBBF24", "red": "#F87171",
        "personal": "#818CF8", "personal_hover": "#6366F1",
        "circle": "#2DD4BF", "circle_hover": "#14B8A6",
    },
}

# One colour per expense category (donut chart and legends)
CAT_COLORS = {
    "Food": "#F59E0B", "Groceries": "#84CC16", "Rent": "#6366F1",
    "Bills": "#64748B", "Transport": "#3B82F6", "Shopping": "#EC4899",
    "Health": "#EF4444", "Education": "#8B5CF6",
    "Entertainment": "#14B8A6", "Other": "#A3A3A3",
}
AVATAR_COLORS = ["#6366F1", "#0D9488", "#F59E0B", "#EC4899", "#3B82F6",
                 "#8B5CF6", "#EF4444", "#14B8A6"]

FONT_CHOICES = ["Inter", "SF Pro Text", "Segoe UI", "Ubuntu", "Cantarell",
                "Noto Sans", "Helvetica"]


def blend(c1, c2, t):
    """Mix two '#rrggbb' colours; t=0 gives c1, t=1 gives c2."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    t = max(0.0, min(1.0, t))
    return "#{:02x}{:02x}{:02x}".format(
        *[int(a[i] + (b[i] - a[i]) * t) for i in range(3)])


def pick_font(root):
    """First installed font from FONT_CHOICES (falls back to Helvetica)."""
    installed = set(tkfont.families(root))
    for name in FONT_CHOICES:
        if name in installed:
            return name
    return "Helvetica"


def make_palette(theme_name, family):
    """A copy of the theme colours that also carries the font name."""
    c = dict(THEMES[theme_name])
    c["font"] = family
    return c


def level_color(c, level):
    """Green -> yellow -> red for budget levels 0, 1, 2."""
    return [c["green"], c["yellow"], c["red"]][level]


def accent_for(c, space):
    """(accent, hover) colours of a space: 'personal' or 'circle'."""
    return c[space], c[space + "_hover"]
