"""
app.py - the main window.

    * Profile picker   ("Who's using SpendSense?")
    * Top bar          brand | [ My Personal Space | My Circle ] | profile menu
    * Two spaces       PersonalSpace and CircleSpace, stacked on top of each
                       other so switching is instant and flicker-free
    * Helpers          saving, the safe Circle read-modify-write, alerts, toast

The two spaces never touch each other's data. The ONLY bridge is the
"Also add to Circle" checkbox, which copies a single expense (amount,
category, note, date) into the Circle and nothing else.
"""
import os
import tkinter as tk
from datetime import date
from tkinter import messagebox

import logic
import storage
import theme
from circle_view import CircleSpace
from personal_view import PersonalSpace
from theme import accent_for
from widgets import (Card, Dialog, FlatButton, Segmented, apply_style, avatar,
                     make_entry)

POLL_MS = 3000          # how often the shared Circle file is checked


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("SpendSense")
        height = min(780, max(660, self.winfo_screenheight() - 90))
        self.geometry("1120x{}".format(height))
        self.minsize(1000, 640)

        self.fam = theme.pick_font(self)
        self.settings = storage.load_settings()
        self.c = theme.make_palette(self.settings["theme"], self.fam)
        apply_style(self, self.c)
        self.configure(bg=self.c["bg"])

        self.profile = None          # {"id", "name"} of the person using it
        self.personal = None         # that person's PRIVATE data
        self.space = "personal"
        self.root_frame = None
        self.personal_view = None
        self.circle_view = None
        self.seg = None
        self.poll_job = None
        self.toast_label = None
        self.circle_mtime = None
        self.start()

    # ================================================================ start
    def start(self):
        profiles = self.settings["profiles"]
        if len(profiles) == 1:
            self.open_profile(profiles[0])
        else:
            self.show_picker()

    def reset_root(self):
        if self.poll_job is not None:
            try:
                self.after_cancel(self.poll_job)
            except tk.TclError:
                pass
            self.poll_job = None
        if self.root_frame is not None:
            self.root_frame.destroy()
        self.root_frame = None
        self.personal_view = None
        self.circle_view = None
        self.seg = None
        self.toast_label = None

    # ========================================================== profile picker
    def show_picker(self):
        self.reset_root()
        self.profile = None
        self.personal = None
        c = self.c
        frame = tk.Frame(self, bg=c["bg"])
        frame.pack(fill="both", expand=True)
        self.root_frame = frame
        inner = tk.Frame(frame, bg=c["bg"])
        inner.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(inner, text="Who's using SpendSense?", bg=c["bg"],
                 fg=c["text"], font=(c["font"], 26, "bold")).pack()
        tk.Label(inner, text="Each person has a private space. Circles are "
                 "shared.", bg=c["bg"], fg=c["muted"],
                 font=(c["font"], 11)).pack(pady=(8, 28))
        row = tk.Frame(inner, bg=c["bg"])
        row.pack()
        for p in self.settings["profiles"]:
            self.tile(row, p["name"], p["name"],
                      lambda prof=p: self.open_profile(prof)).pack(
                side="left", padx=10)
        self.tile(row, "+", "Add person", self.add_person).pack(
            side="left", padx=10)
        FlatButton(inner, "Light mode" if self.settings["theme"] == "dark"
                   else "Dark mode", self.toggle_theme, c, style="ghost",
                   accent=c["muted"], surface=c["bg"]).pack(pady=(30, 0))

    def tile(self, parent, avatar_text, label, command):
        c = self.c
        card = Card(parent, c, padx=30, pady=24)
        card.config(cursor="hand2")
        avatar(card, avatar_text, c, 64).pack()
        tk.Label(card, text=label, bg=c["card"], fg=c["text"],
                 font=(c["font"], 11, "bold")).pack(pady=(10, 0))
        self.bind_click(card, command)
        return card

    def bind_click(self, widget, command):
        widget.bind("<Button-1>", lambda e: command())
        for child in widget.winfo_children():
            self.bind_click(child, command)

    def add_person(self):
        c = self.c
        accent, hover = accent_for(c, "personal")
        dlg = Dialog(self, "Add a person", "Add", accent=accent, hover=hover)
        var = tk.StringVar()
        dlg.first_focus = dlg.field("Name (e.g. Dad, Mom, Son)",
                                    make_entry(dlg.body, var, c, accent))

        def submit():
            try:
                profile = storage.add_profile(self.settings, var.get())
                storage.save_settings(self.settings)
            except (ValueError, storage.StorageError) as e:
                return str(e)
            self.open_profile(profile)
            return None

        dlg.on_submit = submit
        dlg.present()

    def open_profile(self, profile):
        data, warning = storage.load_personal(profile)
        self.profile = profile
        self.personal = data
        self.settings["last"] = profile["id"]
        self.save_settings()
        self.space = "personal"
        self.build_main()
        if warning:
            messagebox.showwarning("SpendSense", warning, parent=self)

    # ============================================================== main screen
    def build_main(self):
        self.reset_root()
        c = self.c
        root = tk.Frame(self, bg=c["bg"])
        root.pack(fill="both", expand=True)
        self.root_frame = root

        # ---- top bar: brand | segmented control | profile menu
        bar = tk.Frame(root, bg=c["card"])
        bar.pack(fill="x")
        inner = tk.Frame(bar, bg=c["card"])
        inner.pack(fill="x", padx=28, pady=10)
        tk.Frame(inner, width=1, height=46, bg=c["card"]).pack(side="left")
        logo = tk.Canvas(inner, width=30, height=30, bg=c["card"],
                         highlightthickness=0)
        logo.pack(side="left")
        logo.create_oval(0, 0, 30, 30, fill=c["personal"], outline="")
        logo.create_text(15, 15, text="S", fill="#FFFFFF",
                         font=(c["font"], 13, "bold"))
        tk.Label(inner, text="SpendSense", bg=c["card"], fg=c["text"],
                 font=(c["font"], 14, "bold")).pack(side="left", padx=10)

        chip = tk.Frame(inner, bg=c["soft"], padx=10, pady=5, cursor="hand2")
        chip.pack(side="right")
        avatar(chip, self.profile["name"], c, 26, surface=c["soft"]).pack(
            side="left")
        tk.Label(chip, text="{}  \u25be".format(self.profile["name"]),
                 bg=c["soft"], fg=c["text"],
                 font=(c["font"], 10, "bold")).pack(side="left", padx=(8, 0))
        self.bind_click_event(chip, self.open_menu)

        accent, _hover = accent_for(c, self.space)
        self.seg = Segmented(inner, [("personal", "My Personal Space"),
                                     ("circle", "My Circle")],
                             self.switch_space, c, accent, self.space)
        self.seg.place(relx=0.5, rely=0.5, anchor="center")
        tk.Frame(root, height=1, bg=c["border"]).pack(fill="x")

        # ---- the two spaces share one cell; tkraise() brings one to front
        content = tk.Frame(root, bg=c["bg"])
        content.pack(fill="both", expand=True)
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, weight=1)
        self.personal_view = PersonalSpace(content, self)
        self.circle_view = CircleSpace(content, self)
        self.personal_view.grid(row=0, column=0, sticky="nsew")
        self.circle_view.grid(row=0, column=0, sticky="nsew")
        self.switch_space(self.space)
        self.poll_job = self.after(POLL_MS, self.poll)

    def bind_click_event(self, widget, handler):
        widget.bind("<Button-1>", handler)
        for child in widget.winfo_children():
            self.bind_click_event(child, handler)

    def switch_space(self, key):
        self.space = key
        accent, _hover = accent_for(self.c, key)
        self.seg.select(key)
        self.seg.set_accent(accent)
        view = self.personal_view if key == "personal" else self.circle_view
        view.refresh()
        view.tkraise()

    def open_menu(self, event):
        c = self.c
        menu = tk.Menu(self, tearoff=0, bg=c["card"], fg=c["text"],
                       activebackground=c["soft_hover"],
                       activeforeground=c["text"], bd=0, relief="flat",
                       font=(c["font"], 10))
        menu.add_command(label="Switch person", command=self.show_picker)
        menu.add_command(label="Light mode" if self.settings["theme"] == "dark"
                         else "Dark mode", command=self.toggle_theme)
        menu.add_separator()
        menu.add_command(label="Quit", command=self.destroy)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def toggle_theme(self):
        self.settings["theme"] = ("dark" if self.settings["theme"] == "light"
                                  else "light")
        self.save_settings()
        self.c = theme.make_palette(self.settings["theme"], self.fam)
        apply_style(self, self.c)
        self.configure(bg=self.c["bg"])
        if self.profile is None:
            self.show_picker()
        else:
            self.build_main()

    # ================================================================ polling
    def circle_path(self):
        return self.personal["circle_file"] if self.personal else None

    def remember_circle_mtime(self):
        try:
            self.circle_mtime = os.path.getmtime(self.circle_path())
        except (OSError, TypeError):
            self.circle_mtime = None

    def poll(self):
        """If someone else changed the shared Circle file, refresh the view."""
        self.poll_job = None
        try:
            path = self.circle_path()
            if path and self.circle_view is not None and os.path.exists(path):
                if os.path.getmtime(path) != self.circle_mtime:
                    self.circle_view.refresh()
        except (OSError, tk.TclError):
            pass
        finally:
            if self.root_frame is not None and self.profile is not None:
                self.poll_job = self.after(POLL_MS, self.poll)

    # ============================================================ saving data
    def save_settings(self):
        try:
            storage.save_settings(self.settings)
        except storage.StorageError as e:
            messagebox.showerror("SpendSense", str(e), parent=self)

    def save_personal(self):
        try:
            storage.save_personal(self.personal)
            return True
        except storage.StorageError as e:
            messagebox.showerror("SpendSense", str(e), parent=self)
            return False

    def save_personal_txn(self, record, editing_id, push):
        """
        Saves a personal transaction. If `push` is True (the 'Also add to
        Circle' box) the expense is ALSO copied into the Circle. Nothing else
        from the personal space ever reaches the Circle.
        """
        p = self.personal
        shared_now = False
        if editing_id is not None:
            for i, t in enumerate(p["transactions"]):
                if t["id"] == editing_id:
                    record["id"] = editing_id
                    record["shared"] = t["shared"]
                    p["transactions"][i] = record
                    break
            else:
                return False
        else:
            record["id"] = p["next_id"]
            p["next_id"] += 1
            record["shared"] = False
            if push and record["type"] == "expense" and self.circle_path():
                d = date.fromisoformat(record["date"])
                ok, result = self.circle_add("expense", record["amount"],
                                             record["category"],
                                             record["note"], d)
                if ok:
                    record["shared"] = True
                    shared_now = True
                else:
                    messagebox.showwarning(
                        "Circle", "Saved privately, but it could not be added "
                        "to the Circle:\n{}".format(result), parent=self)
            p["transactions"].append(record)
        saved = self.save_personal()
        if shared_now and self.circle_view is not None:
            self.circle_view.refresh()
        return saved

    # ====================================================== Circle operations
    def circle_try(self, change):
        """
        Safe read-modify-write on the Circle file.
        Returns (True, result) or (False, error_message).
        """
        path = self.circle_path()
        if not path:
            return False, "No Circle is linked."
        try:
            return True, storage.update_circle(path, change)
        except (logic.CircleError, storage.StorageError, ValueError) as e:
            return False, str(e)

    def circle_action(self, change):
        """Like circle_try but shows an error pop-up. Returns True/False."""
        ok, result = self.circle_try(change)
        if not ok:
            messagebox.showerror("SpendSense", result, parent=self)
        return ok

    def circle_change(self, change, d):
        """
        circle_try + budget alerts: if the change pushes the Circle budget or
        this person's allowance over 80% / 100%, a warning is shown.
        """
        me = self.profile["id"]

        def work(circ):
            before = logic.alert_levels(circ, me, d.year, d.month)
            result = change(circ)
            after = logic.alert_levels(circ, me, d.year, d.month)
            return result, logic.alert_messages(before, after)

        ok, out = self.circle_try(work)
        if not ok:
            return False, out
        result, messages = out
        for text in messages:
            messagebox.showwarning("Heads up", text, parent=self)
        return True, result

    def circle_add(self, kind, amount, category, note, d):
        """Adds an expense / contribution tagged with the current person."""
        me = self.profile["id"]
        return self.circle_change(
            lambda circ: logic.add_circle_txn(circ, kind, me, amount,
                                              category, note, d), d)

    def circle_linked(self):
        """Called after creating / joining / leaving a Circle."""
        if self.circle_view is not None:
            self.circle_view.refresh()

    # ==================================================================== toast
    def toast(self, text):
        """Small message at the bottom that fades away: no pop-up to close."""
        c = self.c
        if self.toast_label is not None:
            try:
                self.toast_label.destroy()
            except tk.TclError:
                pass
        label = tk.Label(self, text=text, bg=c["text"], fg=c["card"],
                         font=(c["font"], 10, "bold"), padx=20, pady=10)
        label.place(relx=0.5, rely=0.97, anchor="s")
        self.toast_label = label
        self.after(2400, lambda: self.drop_toast(label))

    def drop_toast(self, label):
        try:
            label.destroy()
        except tk.TclError:
            pass
        if self.toast_label is label:
            self.toast_label = None
