"""
widgets.py - small reusable pieces that give the app its clean, flat look.

    FlatButton   hover effect, 4 styles          Segmented   pill toggle
    TabBar       underline tabs                  Card        white panel
    ProgressBar  smooth animated bar             Donut       ring chart
    Table        clean list (ttk.Treeview)       Dialog      pop-up form
    avatar(), chip(), make_entry(), make_combo(), stat_card()
"""
import tkinter as tk
from tkinter import ttk

from theme import AVATAR_COLORS, blend


# ----------------------------------------------------------------------------
# Global ttk styling (table, combo box, scrollbar)
# ----------------------------------------------------------------------------
def apply_style(root, c):
    f = c["font"]
    s = ttk.Style(root)
    s.theme_use("clam")
    s.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    s.configure("Treeview", rowheight=38, font=(f, 10), background=c["card"],
                fieldbackground=c["card"], foreground=c["text"],
                borderwidth=0, relief="flat")
    s.configure("Treeview.Heading", font=(f, 9, "bold"),
                background=c["card"], foreground=c["muted"], relief="flat",
                borderwidth=0, padding=(8, 8))
    s.map("Treeview.Heading", background=[("active", c["card"])])
    s.map("Treeview", background=[("selected", c["select"])],
          foreground=[("selected", c["text"])])
    s.configure("TCombobox", padding=5, fieldbackground=c["soft"],
                background=c["soft"], foreground=c["text"],
                arrowcolor=c["muted"], bordercolor=c["soft"],
                lightcolor=c["soft"], darkcolor=c["soft"], relief="flat")
    s.map("TCombobox", fieldbackground=[("readonly", c["soft"])],
          foreground=[("readonly", c["text"])],
          selectbackground=[("readonly", c["soft"])],
          selectforeground=[("readonly", c["text"])])
    s.configure("Vertical.TScrollbar", troughcolor=c["card"],
                background=c["soft_hover"], bordercolor=c["card"],
                arrowcolor=c["muted"], relief="flat")
    root.option_add("*TCombobox*Listbox.background", c["card"])
    root.option_add("*TCombobox*Listbox.foreground", c["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", c["select"])
    root.option_add("*TCombobox*Listbox.selectForeground", c["text"])


# ----------------------------------------------------------------------------
# Buttons and toggles
# ----------------------------------------------------------------------------
class FlatButton(tk.Label):
    """
    A flat button that changes colour when the mouse is over it.
    style: 'primary' (filled accent), 'soft' (grey), 'ghost' (text only),
           'danger' (red tint)
    """

    def __init__(self, parent, text, command, c, style="soft", accent=None,
                 hover=None, surface=None, padx=16, pady=8):
        surface = surface or c["card"]
        accent = accent or c["personal"]
        hover = hover or c["personal_hover"]
        if style == "primary":
            bg, fg, hbg = accent, "#FFFFFF", hover
        elif style == "ghost":
            bg, fg, hbg = surface, accent, blend(accent, surface, 0.88)
        elif style == "danger":
            bg, fg = blend(c["red"], surface, 0.90), c["red"]
            hbg = blend(c["red"], surface, 0.80)
        else:
            bg, fg, hbg = c["soft"], c["text"], c["soft_hover"]
        super().__init__(parent, text=text, bg=bg, fg=fg,
                         font=(c["font"], 10, "bold"), padx=padx, pady=pady,
                         cursor="hand2")
        self.on_click = command
        self.is_enabled = True
        self.look = (bg, fg, hbg, c["faint"])
        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)
        self.bind("<Button-1>", self.click)

    def on_enter(self, _event=None):
        if self.is_enabled:
            self.config(bg=self.look[2])

    def on_leave(self, _event=None):
        if self.is_enabled:
            self.config(bg=self.look[0])

    def click(self, _event=None):
        if self.is_enabled and self.on_click is not None:
            self.on_click()

    def set_enabled(self, flag):
        self.is_enabled = flag
        if flag:
            self.config(fg=self.look[1], bg=self.look[0], cursor="hand2")
        else:
            self.config(fg=self.look[3], cursor="arrow")

    def set_text(self, text):
        self.config(text=text)


class Segmented(tk.Frame):
    """Pill toggle, e.g.  [ My Personal Space | My Circle ]."""

    def __init__(self, parent, items, command, c, accent, selected):
        super().__init__(parent, bg=c["track"], padx=3, pady=3)
        self.c = c
        self.accent = accent
        self.on_select = command
        self.key = selected
        self.labels = {}
        for key, text in items:
            lab = tk.Label(self, text=text, bg=c["track"], fg=c["muted"],
                           font=(c["font"], 10, "bold"), padx=18, pady=7,
                           cursor="hand2")
            lab.pack(side="left")
            lab.bind("<Button-1>", lambda e, k=key: self.select(k, True))
            lab.bind("<Enter>", lambda e, k=key: self.hover(k, True))
            lab.bind("<Leave>", lambda e, k=key: self.hover(k, False))
            self.labels[key] = lab
        self.paint()

    def paint(self):
        c = self.c
        for key, lab in self.labels.items():
            if key == self.key:
                lab.config(bg=c["card"], fg=self.accent)
            else:
                lab.config(bg=c["track"], fg=c["muted"])

    def hover(self, key, inside):
        if key != self.key:
            self.labels[key].config(fg=self.c["text"] if inside
                                    else self.c["muted"])

    def select(self, key, notify=False):
        self.key = key
        self.paint()
        if notify and self.on_select is not None:
            self.on_select(key)

    def set_accent(self, accent):
        self.accent = accent
        self.paint()


class TabBar(tk.Frame):
    """Text tabs with a coloured underline for the active one."""

    def __init__(self, parent, items, command, c, accent, selected, surface):
        super().__init__(parent, bg=surface)
        self.c = c
        self.accent = accent
        self.surface = surface
        self.on_select = command
        self.key = selected
        self.parts = {}
        for key, text in items:
            cell = tk.Frame(self, bg=surface)
            cell.pack(side="left", padx=(0, 24))
            lab = tk.Label(cell, text=text, bg=surface, fg=c["muted"],
                           font=(c["font"], 11, "bold"), cursor="hand2",
                           pady=8)
            lab.pack()
            line = tk.Frame(cell, height=3, bg=surface)
            line.pack(fill="x")
            lab.bind("<Button-1>", lambda e, k=key: self.select(k, True))
            self.parts[key] = (lab, line)
        self.paint()

    def paint(self):
        for key, (lab, line) in self.parts.items():
            on = key == self.key
            lab.config(fg=self.accent if on else self.c["muted"])
            line.config(bg=self.accent if on else self.surface)

    def select(self, key, notify=False):
        self.key = key
        self.paint()
        if notify and self.on_select is not None:
            self.on_select(key)


# ----------------------------------------------------------------------------
# Containers and small visuals
# ----------------------------------------------------------------------------
class Card(tk.Frame):
    """A white panel with a hair-line border."""

    def __init__(self, parent, c, padx=0, pady=0):
        super().__init__(parent, bg=c["card"], highlightbackground=c["border"],
                         highlightcolor=c["border"], highlightthickness=1,
                         padx=padx, pady=pady)


def stat_card(parent, c, title):
    """Card with a small title, a big number and a caption underneath."""
    card = Card(parent, c, padx=18, pady=14)
    tk.Label(card, text=title, bg=c["card"], fg=c["muted"],
             font=(c["font"], 9), anchor="w").pack(fill="x")
    value = tk.Label(card, text="", bg=c["card"], fg=c["text"],
                     font=(c["font"], 20, "bold"), anchor="w")
    value.pack(fill="x", pady=(2, 0))
    sub = tk.Label(card, text="", bg=c["card"], fg=c["muted"],
                   font=(c["font"], 9), anchor="w")
    sub.pack(fill="x")
    return card, value, sub


def chip(parent, text, bg, fg, c):
    """Tiny rounded-looking label, e.g. 'Organizer'."""
    return tk.Label(parent, text=text, bg=bg, fg=fg,
                    font=(c["font"], 8, "bold"), padx=8, pady=2)


def avatar(parent, name, c, diameter=36, surface=None):
    """Round coloured circle with the first letter of the name."""
    cv = tk.Canvas(parent, width=diameter, height=diameter,
                   bg=surface or c["card"], highlightthickness=0)
    color = AVATAR_COLORS[sum(ord(ch) for ch in name) % len(AVATAR_COLORS)]
    cv.create_oval(1, 1, diameter - 1, diameter - 1, fill=color, outline="")
    cv.create_text(diameter / 2.0, diameter / 2.0,
                   text=(name[:1] or "?").upper(), fill="#FFFFFF",
                   font=(c["font"], max(8, int(diameter * 0.38)), "bold"))
    return cv


class ProgressBar(tk.Canvas):
    """Rounded progress bar that glides smoothly to its new value."""

    def __init__(self, parent, c, height=10, width=None, surface=None):
        opts = {"height": height, "bg": surface or c["card"],
                "highlightthickness": 0}
        if width:
            opts["width"] = width
        super().__init__(parent, **opts)
        self.c = c
        self.bar_h = height
        self.target = 0.0
        self.shown = 0.0
        self.color = c["green"]
        self.job = None
        self.bind("<Configure>", lambda e: self.draw())

    def set(self, pct, color, animate=True):
        self.target = max(0.0, float(pct))
        self.color = color
        if self.job is not None:
            try:
                self.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if not animate or self.winfo_width() <= 1:
            self.shown = self.target
            self.draw()
        else:
            self.glide()

    def glide(self):
        """One animation step (about 60 per second) towards the target."""
        self.job = None
        try:
            diff = self.target - self.shown
            if abs(diff) < 0.4:
                self.shown = self.target
                self.draw()
                return
            self.shown += diff * 0.22
            self.draw()
            self.job = self.after(16, self.glide)
        except tk.TclError:          # window was closed meanwhile
            self.job = None

    def draw(self):
        c = self.c
        self.delete("all")
        w = max(self.winfo_width(), 1)
        h = self.bar_h
        r = h / 2.0
        if w <= h:
            return
        self.create_line(r, r, w - r, r, width=h, capstyle="round",
                         fill=c["track"])
        frac = min(self.shown, 100.0) / 100.0
        if frac > 0:
            self.create_line(r, r, r + (w - 2 * r) * frac, r, width=h,
                             capstyle="round", fill=self.color)


class Donut(tk.Canvas):
    """Ring chart of {name: amount}; colours come from a colour map."""

    def __init__(self, parent, c, diameter=176, thickness=22):
        super().__init__(parent, width=diameter, height=diameter,
                         bg=c["card"], highlightthickness=0)
        self.c = c
        self.diam = diameter
        self.thick = thickness

    def set(self, data, colors, title, value, empty_text):
        c = self.c
        f = c["font"]
        self.delete("all")
        pad = 12
        box = (pad, pad, self.diam - pad, self.diam - pad)
        mid = self.diam / 2.0
        total = sum(data.values())
        if total <= 0:
            self.create_oval(*box, outline=c["track"], width=self.thick)
            self.create_text(mid, mid, text=empty_text, fill=c["muted"],
                             font=(f, 9), justify="center")
            return
        ordered = sorted(data.items(), key=lambda p: p[1], reverse=True)
        if len(ordered) == 1:
            self.create_oval(*box, outline=colors.get(ordered[0][0], c["muted"]),
                             width=self.thick)
        else:
            start = 90.0
            for name, amount in ordered:
                sweep = amount / total * 360.0
                self.create_arc(*box, start=start, extent=-sweep, style="arc",
                                outline=colors.get(name, c["muted"]),
                                width=self.thick)
                start -= sweep
        self.create_text(mid, mid - 10, text=title, fill=c["muted"],
                         font=(f, 9))
        self.create_text(mid, mid + 9, text=value, fill=c["text"],
                         font=(f, 12, "bold"))


class Table(tk.Frame):
    """Clean list built on ttk.Treeview with striped rows and a scrollbar."""

    def __init__(self, parent, c, columns, height=8):
        """columns: [(key, title, width, anchor, stretch), ...]"""
        super().__init__(parent, bg=c["card"])
        keys = [col[0] for col in columns]
        self.tree = ttk.Treeview(self, columns=keys, show="headings",
                                 selectmode="browse", height=height)
        for key, title, width, anchor, stretch in columns:
            self.tree.heading(key, text=title, anchor=anchor)
            self.tree.column(key, width=width, minwidth=40, anchor=anchor,
                             stretch=stretch)
        self.tree.tag_configure("odd", background=blend(c["card"], c["soft"], 0.6))
        self.tree.tag_configure("positive", foreground=c["green"])
        bar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")

    def set_rows(self, rows):
        """rows: [(iid, values, extra_tags), ...]"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        for n, (iid, values, tags) in enumerate(rows):
            all_tags = tuple(tags) + (("odd",) if n % 2 else ())
            self.tree.insert("", "end", iid=iid, values=values, tags=all_tags)

    def selected(self):
        sel = self.tree.selection()
        return sel[0] if sel else None


# ----------------------------------------------------------------------------
# Form fields and dialogs
# ----------------------------------------------------------------------------
def make_entry(parent, var, c, accent=None):
    """Filled, borderless text box that gets an accent outline on focus."""
    return tk.Entry(parent, textvariable=var, font=(c["font"], 11),
                    bg=c["soft"], fg=c["text"], insertbackground=c["text"],
                    relief="flat", bd=0, highlightthickness=2,
                    highlightbackground=c["soft"],
                    highlightcolor=accent or c["personal"])


def make_combo(parent, var, values, c):
    return ttk.Combobox(parent, textvariable=var, values=values,
                        state="readonly", font=(c["font"], 10))


class Dialog(tk.Toplevel):
    """
    Pop-up form. Subclasses add fields to self.body and set self.on_submit
    to a function that returns None on success or an error message (shown in
    red, the dialog stays open).
    """

    def __init__(self, app, title, submit_text="Save", accent=None, hover=None):
        super().__init__(app)
        c = app.c
        self.app = app
        self.c = c
        self.on_submit = None
        self.first_focus = None
        self.configure(bg=c["card"])
        self.title(title)
        self.resizable(False, False)
        self.transient(app)
        tk.Label(self, text=title, bg=c["card"], fg=c["text"],
                 font=(c["font"], 15, "bold"), anchor="w").pack(
            fill="x", padx=26, pady=(22, 0))
        self.body = tk.Frame(self, bg=c["card"])
        self.body.pack(fill="x", padx=26, pady=(4, 0))
        tk.Frame(self.body, width=360, height=1, bg=c["card"]).pack()
        self.error = tk.Label(self, text="", bg=c["card"], fg=c["red"],
                              font=(c["font"], 9), anchor="w")
        self.error.pack(fill="x", padx=26, pady=(8, 0))
        foot = tk.Frame(self, bg=c["card"])
        foot.pack(fill="x", padx=26, pady=(10, 22))
        self.save_btn = FlatButton(foot, submit_text, self.submit, c,
                                   style="primary", accent=accent,
                                   hover=hover)
        self.save_btn.pack(side="right")
        FlatButton(foot, "Cancel", self.destroy, c, style="ghost",
                   accent=c["muted"]).pack(side="right", padx=(0, 8))

    def label(self, text):
        tk.Label(self.body, text=text, bg=self.c["card"], fg=self.c["muted"],
                 font=(self.c["font"], 9), anchor="w").pack(
            fill="x", pady=(12, 4))

    def field(self, text, widget):
        """Caption + widget stacked in the dialog."""
        self.label(text)
        widget.pack(fill="x", ipady=5)
        return widget

    def submit(self):
        if self.on_submit is None:
            return
        message = self.on_submit()
        if message:
            self.error.config(text=message)
        else:
            self.destroy()

    def present(self):
        """Centre over the main window, make modal and focus first field."""
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = self.app.winfo_rootx() + (self.app.winfo_width() - w) // 2
        y = self.app.winfo_rooty() + (self.app.winfo_height() - h) // 3
        self.geometry("+{}+{}".format(max(x, 0), max(y, 0)))
        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self.submit())
        if self.first_focus is not None:
            self.first_focus.focus_set()


def ask_amount(app, title, label, initial, on_done, accent, hover,
               allow_zero=False):
    """Small dialog asking for one amount; calls on_done(value)."""
    import logic
    dlg = Dialog(app, title, "Save", accent=accent, hover=hover)
    var = tk.StringVar(value=initial)
    dlg.first_focus = dlg.field(label, make_entry(dlg.body, var, app.c, accent))

    def submit():
        try:
            value = logic.parse_amount(var.get(), allow_zero=allow_zero)
        except ValueError as e:
            return str(e)
        on_done(value)
        return None

    dlg.on_submit = submit
    dlg.present()
    return dlg
