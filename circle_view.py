"""
circle_view.py - "My Circle" (the shared space).

This file only ever reads the CIRCLE file. It has no access to anybody's
personal income or personal expenses.

Pages (tabs):   Overview | Expenses | Members | Bills
"""
import os
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox

import logic
import storage
from theme import accent_for, blend, level_color
from widgets import (Card, Dialog, FlatButton, ProgressBar, TabBar, Table,
                     ask_amount, avatar, chip, make_combo, make_entry)

ALL_MEMBERS = "All members"
ALL_CATS = "All categories"
MAX_OVERVIEW_MEMBERS = 5


def short_date(d):
    return "{} {}".format(d.day, d.strftime("%b"))


def due_text(due, status):
    if status == "overdue":
        return "overdue since {}".format(short_date(due))
    if status == "today":
        return "due today"
    return "due {}".format(short_date(due))


def ordinal(n):
    if 10 <= n % 100 <= 20:
        return "{}th".format(n)
    return "{}{}".format(n, {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


class CircleSpace(tk.Frame):
    def __init__(self, parent, app):
        c = app.c
        super().__init__(parent, bg=c["bg"])
        self.app = app
        self.c = c
        self.accent, self.hover = accent_for(c, "circle")
        self.circle = None
        today = date.today()
        self.view_year, self.view_month = today.year, today.month
        self.var_member = tk.StringVar(value=ALL_MEMBERS)
        self.var_cat = tk.StringVar(value=ALL_CATS)
        self.member_ids = {}           # display name -> member id (for filter)

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.onboard = self.build_onboarding()
        self.main = self.build_main()
        self.onboard.grid(row=0, column=0, sticky="nsew")
        self.main.grid(row=0, column=0, sticky="nsew")
        self.var_member.trace_add("write", lambda *a: self.fill_expenses())
        self.var_cat.trace_add("write", lambda *a: self.fill_expenses())

    # ================================================================ build
    def build_onboarding(self):
        c = self.c
        frame = tk.Frame(self, bg=c["bg"])
        inner = tk.Frame(frame, bg=c["bg"])
        inner.place(relx=0.5, rely=0.42, anchor="center")
        tk.Label(inner, text="Spend together.\nStay private.", bg=c["bg"],
                 fg=c["text"], font=(c["font"], 28, "bold"),
                 justify="center").pack()
        tk.Label(inner, text="A Circle is a shared space for your family or "
                 "flatmates.\nEveryone sees the shared budget and who spent "
                 "what.\nYour personal income and expenses are never shown.",
                 bg=c["bg"], fg=c["muted"], font=(c["font"], 11),
                 justify="center").pack(pady=(14, 22))
        row = tk.Frame(inner, bg=c["bg"])
        row.pack()
        FlatButton(row, "Create a Circle", self.open_create, c,
                   style="primary", accent=self.accent, hover=self.hover,
                   surface=c["bg"], padx=22, pady=10).pack(side="left")
        FlatButton(row, "Join a Circle", self.open_join, c, style="soft",
                   surface=c["bg"], padx=22, pady=10).pack(side="left",
                                                           padx=(12, 0))
        self.onboard_msg = tk.Label(inner, text="", bg=c["bg"], fg=c["red"],
                                    font=(c["font"], 10), wraplength=480,
                                    justify="center")
        self.onboard_msg.pack(pady=(16, 0))
        return frame

    def build_main(self):
        c = self.c
        frame = tk.Frame(self, bg=c["bg"])
        head = tk.Frame(frame, bg=c["bg"])
        head.pack(fill="x", padx=32, pady=(24, 0))
        texts = tk.Frame(head, bg=c["bg"])
        texts.pack(side="left")
        self.title_label = tk.Label(texts, text="", bg=c["bg"], fg=c["text"],
                                    font=(c["font"], 20, "bold"), anchor="w")
        self.title_label.pack(anchor="w")
        self.subtitle = tk.Label(texts, text="", bg=c["bg"], fg=c["muted"],
                                 font=(c["font"], 10), anchor="w")
        self.subtitle.pack(anchor="w")
        FlatButton(head, "+  Add expense", self.open_expense, c,
                   style="primary", accent=self.accent, hover=self.hover,
                   surface=c["bg"], padx=20).pack(side="right")
        FlatButton(head, "Contribute", self.open_contribute, c, style="soft",
                   surface=c["bg"]).pack(side="right", padx=(0, 10))

        self.tabs = TabBar(frame, [("overview", "Overview"),
                                   ("expenses", "Expenses"),
                                   ("members", "Members"),
                                   ("bills", "Bills")],
                           self.show_page, c, self.accent, "overview",
                           c["bg"])
        self.tabs.pack(fill="x", padx=32, pady=(14, 0))
        tk.Frame(frame, height=1, bg=c["border"]).pack(fill="x", padx=32)

        self.stack = tk.Frame(frame, bg=c["bg"])
        self.stack.pack(fill="both", expand=True, padx=32, pady=18)
        self.stack.grid_rowconfigure(0, weight=1)
        self.stack.grid_columnconfigure(0, weight=1)
        self.pages = {"overview": self.build_overview(),
                      "expenses": self.build_expenses(),
                      "members": self.build_members(),
                      "bills": self.build_bills()}
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")
        self.show_page("overview")
        return frame

    def show_page(self, key):
        self.pages[key].tkraise()
        self.tabs.select(key)

    # ---------------------------------------------------------- overview
    def build_overview(self):
        c = self.c
        page = tk.Frame(self.stack, bg=c["bg"])
        page.grid_columnconfigure(0, weight=2, uniform="col")
        page.grid_columnconfigure(1, weight=3, uniform="col")

        # recurring bills reminder banner (hidden when nothing is due)
        self.banner = tk.Frame(page, bg=blend(c["yellow"], c["card"], 0.86),
                               highlightthickness=1,
                               highlightbackground=blend(c["yellow"],
                                                         c["card"], 0.55),
                               padx=16, pady=8)
        self.banner.grid(row=0, column=0, columnspan=2, sticky="ew",
                         pady=(0, 14))

        # shared budget card
        bud = Card(page, c, padx=20, pady=16)
        bud.grid(row=1, column=0, sticky="nsew", padx=(0, 14))
        self.bud_title = tk.Label(bud, text="Shared budget", bg=c["card"],
                                  fg=c["muted"], font=(c["font"], 9),
                                  anchor="w")
        self.bud_title.pack(fill="x")
        self.bud_big = tk.Label(bud, text="", bg=c["card"], fg=c["text"],
                                font=(c["font"], 20, "bold"), anchor="w")
        self.bud_big.pack(fill="x", pady=(2, 0))
        self.bud_sub = tk.Label(bud, text="", bg=c["card"], fg=c["muted"],
                                font=(c["font"], 10), anchor="w",
                                wraplength=300, justify="left")
        self.bud_sub.pack(fill="x")
        self.bud_bar = ProgressBar(bud, c, height=12)
        self.bud_bar.pack(fill="x", pady=(14, 0))
        self.bud_alert = tk.Label(bud, text="", bg=c["card"], fg=c["muted"],
                                  font=(c["font"], 10, "bold"), anchor="w",
                                  wraplength=300, justify="left")
        self.bud_alert.pack(fill="x", pady=(10, 0))
        foot = tk.Frame(bud, bg=c["card"])
        foot.pack(side="bottom", fill="x", pady=(14, 0))
        self.edit_budget_btn = FlatButton(foot, "Edit budget", self.edit_budget,
                                          c, style="soft")
        self.budget_note = tk.Label(foot, text="", bg=c["card"], fg=c["muted"],
                                    font=(c["font"], 9), anchor="w")

        # members card (contributed / spent / allowance)
        mem = Card(page, c, padx=20, pady=16)
        mem.grid(row=1, column=1, sticky="nsew")
        tk.Label(mem, text="Members", bg=c["card"], fg=c["text"],
                 font=(c["font"], 11, "bold"), anchor="w").pack(fill="x")
        tk.Label(mem, text="Contributed and spent this month",
                 bg=c["card"], fg=c["muted"], font=(c["font"], 9),
                 anchor="w").pack(fill="x")
        self.member_rows = tk.Frame(mem, bg=c["card"])
        self.member_rows.pack(fill="both", expand=True, pady=(8, 0))

        tk.Label(page, text="Your personal income and personal expenses are "
                 "never shown here.", bg=c["bg"], fg=c["faint"],
                 font=(c["font"], 9)).grid(row=2, column=0, columnspan=2,
                                           sticky="w", pady=(14, 0))
        page.grid_rowconfigure(1, weight=1)
        return page

    # ---------------------------------------------------------- expenses
    def build_expenses(self):
        c = self.c
        page = tk.Frame(self.stack, bg=c["bg"])
        card = Card(page, c, padx=20, pady=16)
        card.pack(fill="both", expand=True)

        bar = tk.Frame(card, bg=c["card"])
        bar.pack(fill="x", pady=(0, 12))
        FlatButton(bar, "\u2039", self.prev_month, c, style="soft",
                   padx=12).pack(side="left")
        self.month_label = tk.Label(bar, text="", bg=c["card"], fg=c["text"],
                                    font=(c["font"], 11, "bold"), width=16)
        self.month_label.pack(side="left")
        FlatButton(bar, "\u203a", self.next_month, c, style="soft",
                   padx=12).pack(side="left")
        FlatButton(bar, "Export report", self.export, c, style="soft").pack(
            side="right")
        self.cat_box = make_combo(bar, self.var_cat, [ALL_CATS], c)
        self.cat_box.config(width=16)
        self.cat_box.pack(side="right", padx=(0, 10))
        self.member_box = make_combo(bar, self.var_member, [ALL_MEMBERS], c)
        self.member_box.config(width=16)
        self.member_box.pack(side="right", padx=(0, 8))

        foot = tk.Frame(card, bg=c["card"])
        foot.pack(side="bottom", fill="x", pady=(12, 0))
        FlatButton(foot, "Delete", self.delete_selected, c,
                   style="danger").pack(side="left")
        self.sum_label = tk.Label(foot, text="", bg=c["card"], fg=c["muted"],
                                  font=(c["font"], 9))
        self.sum_label.pack(side="right")

        self.table = Table(card, c, [
            ("date", "DATE", 110, "w", False),
            ("member", "ADDED BY", 130, "w", False),
            ("category", "CATEGORY", 140, "w", False),
            ("note", "NOTE", 300, "w", True),
            ("amount", "AMOUNT", 130, "e", False)], height=6)
        self.table.pack(fill="both", expand=True)
        return page

    # ----------------------------------------------------------- members
    def build_members(self):
        c = self.c
        page = tk.Frame(self.stack, bg=c["bg"])
        card = Card(page, c, padx=20, pady=16)
        card.pack(fill="x", anchor="n")
        tk.Label(card, text="People in this Circle", bg=c["card"],
                 fg=c["text"], font=(c["font"], 11, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(card, text="An allowance is a soft monthly spending limit "
                 "for one person. It warns, it never blocks.", bg=c["card"],
                 fg=c["muted"], font=(c["font"], 9), anchor="w").pack(fill="x")
        self.people = tk.Frame(card, bg=c["card"])
        self.people.pack(fill="x", pady=(8, 0))

        info = Card(page, c, padx=20, pady=16)
        info.pack(fill="x", anchor="n", pady=(14, 0))
        tk.Label(info, text="Invite someone", bg=c["card"], fg=c["text"],
                 font=(c["font"], 11, "bold"), anchor="w").pack(fill="x")
        self.file_label = tk.Label(info, text="", bg=c["card"], fg=c["muted"],
                                   font=(c["font"], 9), anchor="w",
                                   justify="left", wraplength=800)
        self.file_label.pack(fill="x", pady=(4, 12))
        FlatButton(info, "Leave this Circle on this device", self.unlink, c,
                   style="danger").pack(anchor="w")
        return page

    # ------------------------------------------------------------- bills
    def build_bills(self):
        c = self.c
        page = tk.Frame(self.stack, bg=c["bg"])
        card = Card(page, c, padx=20, pady=16)
        card.pack(fill="x", anchor="n")
        top = tk.Frame(card, bg=c["card"])
        top.pack(fill="x")
        texts = tk.Frame(top, bg=c["card"])
        texts.pack(side="left")
        tk.Label(texts, text="Recurring bills", bg=c["card"], fg=c["text"],
                 font=(c["font"], 11, "bold"), anchor="w").pack(anchor="w")
        tk.Label(texts, text="Fixed monthly bills. 'Mark Paid' adds the "
                 "expense for you.", bg=c["card"], fg=c["muted"],
                 font=(c["font"], 9)).pack(anchor="w")
        self.add_bill_btn = FlatButton(top, "+  Add bill", self.open_bill, c,
                                       style="soft")
        self.bill_rows = tk.Frame(card, bg=c["card"])
        self.bill_rows.pack(fill="x", pady=(8, 0))
        return page

    # ============================================================= refresh
    def show_onboarding(self, message=""):
        self.circle = None
        self.onboard_msg.config(text=message)
        self.onboard.tkraise()

    def refresh(self):
        path = self.app.circle_path()
        if not path:
            self.show_onboarding()
            return
        try:
            circ = storage.load_circle(path)
        except storage.StorageError as e:
            self.show_onboarding("{}\n\nYou can create or join another Circle."
                                 .format(e))
            return
        me = self.app.profile["id"]
        if logic.member_by_id(circ, me) is None:
            self.show_onboarding("You are not a member of this Circle.")
            return
        self.circle = circ
        self.app.remember_circle_mtime()
        self.me = me
        self.is_org = logic.is_organizer(circ, me)
        self.main.tkraise()
        n = len(circ["members"])
        self.title_label.config(text=circ["name"])
        self.subtitle.config(text="{} member{}  -  you are {}".format(
            n, "" if n == 1 else "s",
            "the organizer" if self.is_org else
            "a member of {}'s Circle".format(
                logic.member_name(circ, circ["organizer"]))))
        self.fill_overview()
        self.fill_filters()
        self.fill_expenses()
        self.fill_people()
        self.fill_bills()

    # ---- overview
    def fill_overview(self):
        c = self.c
        circ = self.circle
        today = date.today()
        stats = logic.circle_month_stats(circ, today.year, today.month)
        budget, spent = circ["budget"], stats["spent"]
        self.bud_title.config(text="Shared budget  -  {} {}".format(
            logic.MONTHS[today.month - 1], today.year))
        if budget <= 0:
            self.bud_big.config(text="No budget yet", fg=c["text"])
            self.bud_sub.config(text="{} spent this month.".format(
                logic.money_short(spent)))
            self.bud_bar.set(0, c["green"])
            self.bud_alert.config(text="")
        else:
            level = logic.budget_level(spent, budget)
            color = level_color(c, level)
            pct = logic.percent_used(spent, budget)
            if spent > budget:
                self.bud_big.config(text="Over by {}".format(
                    logic.money_short(spent - budget)), fg=color)
            else:
                self.bud_big.config(text="{} left".format(
                    logic.money_short(budget - spent)), fg=c["text"])
            self.bud_sub.config(text="{} of {} spent  -  {:.0f}% used".format(
                logic.money_short(spent), logic.money_short(budget), pct))
            self.bud_bar.set(pct, color)
            self.bud_alert.config(text=["", "Over 80% of the shared budget "
                                        "is used.", "The shared budget has "
                                        "been exceeded."][level], fg=color)
        self.edit_budget_btn.pack_forget()
        self.budget_note.pack_forget()
        if self.is_org:
            self.edit_budget_btn.pack(anchor="w")
        else:
            self.budget_note.config(text="Budget is set by {}".format(
                logic.member_name(circ, circ["organizer"])))
            self.budget_note.pack(anchor="w")
        self.fill_banner()
        self.fill_member_rows(stats)

    def fill_banner(self):
        c = self.c
        tint = self.banner.cget("bg")
        for child in self.banner.winfo_children():
            child.destroy()
        today = date.today()
        due = logic.bills_due(self.circle, today)
        if not due:
            self.banner.grid_remove()
            return
        self.banner.grid()
        for bill, due_date, status in due[:2]:
            key = logic.bill_occurrence(bill, today)[0]
            row = tk.Frame(self.banner, bg=tint)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=bill["name"], bg=tint, fg=c["text"],
                     font=(c["font"], 10, "bold")).pack(side="left")
            tk.Label(row, text="  {}  -  {}".format(
                logic.money_short(bill["amount"]), due_text(due_date, status)),
                bg=tint, fg=c["red"] if status == "overdue" else c["muted"],
                font=(c["font"], 10)).pack(side="left")
            FlatButton(row, "Mark Paid",
                       lambda b=bill["id"], k=key: self.mark_paid(b, k), c,
                       style="primary", accent=self.accent, hover=self.hover,
                       surface=tint, padx=14, pady=4).pack(side="right")
        if len(due) > 2:
            tk.Label(self.banner, text="+{} more in the Bills tab".format(
                len(due) - 2), bg=tint, fg=c["muted"],
                font=(c["font"], 9)).pack(anchor="w")

    def fill_member_rows(self, stats):
        c = self.c
        circ = self.circle
        for child in self.member_rows.winfo_children():
            child.destroy()
        zero = {"spent": 0.0, "contributed": 0.0}
        for m in circ["members"][:MAX_OVERVIEW_MEMBERS]:
            s = stats["by_member"].get(m["id"], zero)
            row = tk.Frame(self.member_rows, bg=c["card"])
            row.pack(fill="x", pady=7)
            avatar(row, m["name"], c, 38).pack(side="left")
            names = tk.Frame(row, bg=c["card"])
            names.pack(side="left", padx=12)
            tk.Label(names, text=m["name"] + ("  (you)" if m["id"] == self.me
                                              else ""),
                     bg=c["card"], fg=c["text"],
                     font=(c["font"], 10, "bold")).pack(anchor="w")
            tk.Label(names, text="Organizer" if m["id"] == circ["organizer"]
                     else "Member", bg=c["card"], fg=c["muted"],
                     font=(c["font"], 9)).pack(anchor="w")
            right = tk.Frame(row, bg=c["card"])
            right.pack(side="right")
            if m["allowance"] > 0:
                left = m["allowance"] - s["spent"]
                level = logic.budget_level(s["spent"], m["allowance"])
                box = self.stack_pair(right, "Allowance left" if left >= 0
                                      else "Over allowance",
                                      logic.money_short(abs(left)),
                                      level_color(c, level) if level
                                      else c["text"])
                bar = ProgressBar(box, c, height=5, width=96)
                bar.pack(pady=(4, 0))
                bar.set(logic.percent_used(s["spent"], m["allowance"]),
                        level_color(c, level), animate=False)
            self.stack_pair(right, "Spent", logic.money_short(s["spent"]),
                            c["text"])
            self.stack_pair(right, "Contributed",
                            logic.money_short(s["contributed"]), c["green"]
                            if s["contributed"] > 0 else c["muted"])
        extra = len(circ["members"]) - MAX_OVERVIEW_MEMBERS
        if extra > 0:
            tk.Label(self.member_rows, text="+{} more in the Members tab".format(
                extra), bg=c["card"], fg=c["muted"], font=(c["font"], 9),
                anchor="w").pack(fill="x", pady=(4, 0))

    def stack_pair(self, parent, caption, value, color):
        c = self.c
        box = tk.Frame(parent, bg=c["card"])
        box.pack(side="right", padx=(18, 0))
        tk.Label(box, text=caption, bg=c["card"], fg=c["muted"],
                 font=(c["font"], 8)).pack(anchor="e")
        tk.Label(box, text=value, bg=c["card"], fg=color,
                 font=(c["font"], 11, "bold")).pack(anchor="e")
        return box

    # ---- expenses
    def fill_filters(self):
        circ = self.circle
        names = [m["name"] for m in circ["members"]]
        self.member_ids = {m["name"]: m["id"] for m in circ["members"]}
        self.member_box.config(values=[ALL_MEMBERS] + names)
        self.cat_box.config(values=[ALL_CATS] + logic.EXPENSE_CATS)
        if self.var_member.get() not in names + [ALL_MEMBERS]:
            self.var_member.set(ALL_MEMBERS)

    def fill_expenses(self):
        if self.circle is None:
            return
        circ = self.circle
        self.month_label.config(text="{} {}".format(
            logic.MONTHS[self.view_month - 1], self.view_year))
        member_id = self.member_ids.get(self.var_member.get())
        category = (None if self.var_cat.get() == ALL_CATS
                    else self.var_cat.get())
        rows = []
        spent = 0.0
        for t in logic.filter_circle(circ, self.view_year, self.view_month,
                                     member_id, category):
            d = date.fromisoformat(t["date"]).strftime("%d-%m-%Y")
            contribution = t["kind"] == "contribution"
            if not contribution:
                spent += t["amount"]
            rows.append((str(t["id"]),
                         (d, logic.member_name(circ, t["member"]),
                          t["category"], t["note"],
                          "{}{:,.2f}".format("+" if contribution else "-",
                                             t["amount"])),
                         ("positive",) if contribution else ()))
        self.table.set_rows(rows)
        self.sum_label.config(text="{} entr{}  -  {} spent".format(
            len(rows), "y" if len(rows) == 1 else "ies",
            logic.money_short(spent)))

    def prev_month(self):
        self.view_year, self.view_month = logic.prev_month(
            self.view_year, self.view_month)
        self.fill_expenses()

    def next_month(self):
        self.view_year, self.view_month = logic.next_month(
            self.view_year, self.view_month)
        self.fill_expenses()

    def delete_selected(self):
        iid = self.table.selected()
        if iid is None:
            self.app.toast("Select an entry in the list first.")
            return
        if not messagebox.askyesno("Delete entry", "Delete this entry from "
                                   "the Circle?", parent=self.app):
            return
        ok = self.app.circle_action(lambda circ: logic.delete_circle_txn(
            circ, int(iid), self.me))
        if ok:
            self.refresh()
            self.app.toast("Entry deleted")

    def export(self):
        y, m = self.view_year, self.view_month
        path = filedialog.asksaveasfilename(
            parent=self.app, title="Export monthly report",
            defaultextension=".csv",
            initialfile="SpendSense_{}_{}-{:02d}.csv".format(
                logic.slugify(self.circle["name"]), y, m),
            filetypes=[("CSV file (Excel)", "*.csv"),
                       ("Text report", "*.txt")])
        if not path:
            return
        try:
            logic.write_export(self.circle, y, m, path)
        except OSError as e:
            messagebox.showerror("SpendSense", "Could not save the report:\n"
                                 "{}".format(e), parent=self.app)
            return
        self.app.toast("Report saved")

    # ---- members
    def fill_people(self):
        c = self.c
        circ = self.circle
        for child in self.people.winfo_children():
            child.destroy()
        for m in circ["members"]:
            row = tk.Frame(self.people, bg=c["card"])
            row.pack(fill="x", pady=7)
            avatar(row, m["name"], c, 38).pack(side="left")
            tk.Label(row, text=m["name"] + ("  (you)" if m["id"] == self.me
                                            else ""),
                     bg=c["card"], fg=c["text"],
                     font=(c["font"], 10, "bold")).pack(side="left", padx=12)
            if m["id"] == circ["organizer"]:
                chip(row, "ORGANIZER", blend(self.accent, c["card"], 0.88),
                     self.accent, c).pack(side="left")
            if self.is_org:
                FlatButton(row, "Set allowance",
                           lambda mid=m["id"]: self.set_allowance(mid), c,
                           style="soft", padx=12, pady=5).pack(side="right")
            limit = ("{} / month".format(logic.money_short(m["allowance"]))
                     if m["allowance"] > 0 else "No limit")
            tk.Label(row, text=limit, bg=c["card"], fg=c["muted"],
                     font=(c["font"], 10)).pack(side="right", padx=14)
        self.file_label.config(text="Share this file with the people you want "
                              "to invite. They choose 'Join a Circle' and "
                              "pick it:\n{}".format(self.app.circle_path()))

    # ---- bills
    def fill_bills(self):
        c = self.c
        for child in self.bill_rows.winfo_children():
            child.destroy()
        self.add_bill_btn.pack_forget()
        if self.is_org:
            self.add_bill_btn.pack(side="right")
        today = date.today()
        bills = self.circle["bills"]
        if not bills:
            tk.Label(self.bill_rows, text="No bills yet." + (
                " Tap  + Add bill  to add rent, Wi-Fi or electricity."
                if self.is_org else " The organizer can add them."),
                bg=c["card"], fg=c["muted"], font=(c["font"], 10),
                anchor="w").pack(fill="x", pady=10)
            return
        for bill in bills:
            key, due, status = logic.bill_occurrence(bill, today)
            row = tk.Frame(self.bill_rows, bg=c["card"])
            row.pack(fill="x", pady=7)
            names = tk.Frame(row, bg=c["card"])
            names.pack(side="left")
            tk.Label(names, text=bill["name"], bg=c["card"], fg=c["text"],
                     font=(c["font"], 10, "bold")).pack(anchor="w")
            tk.Label(names, text="{}  -  due on the {} of every month".format(
                logic.money_short(bill["amount"]), ordinal(bill["due_day"])),
                bg=c["card"], fg=c["muted"], font=(c["font"], 9)).pack(
                anchor="w")
            if self.is_org:
                FlatButton(row, "Remove",
                           lambda b=bill["id"]: self.remove_bill(b), c,
                           style="danger", padx=12, pady=5).pack(side="right")
            due_now = status != "upcoming"
            FlatButton(row, "Mark Paid",
                       lambda b=bill["id"], k=key: self.mark_paid(b, k), c,
                       style="primary" if due_now else "soft",
                       accent=self.accent, hover=self.hover, padx=12,
                       pady=5).pack(side="right", padx=(0, 8))
            if status == "overdue":
                chip(row, "OVERDUE", blend(c["red"], c["card"], 0.88),
                     c["red"], c).pack(side="right", padx=(0, 10))
            elif status in ("today", "soon"):
                chip(row, "DUE " + ("TODAY" if status == "today" else
                                    short_date(due).upper()),
                     blend(c["yellow"], c["card"], 0.82), c["text"],
                     c).pack(side="right", padx=(0, 10))
            else:
                chip(row, "NEXT " + short_date(due).upper(), c["soft"],
                     c["muted"], c).pack(side="right", padx=(0, 10))

    # ============================================================= actions
    def after_change(self):
        self.refresh()

    def open_expense(self):
        EntryDialog(self.app, "expense", self.after_change)

    def open_contribute(self):
        EntryDialog(self.app, "contribution", self.after_change)

    def open_bill(self):
        BillDialog(self.app, self.after_change)

    def open_create(self):
        CreateCircleDialog(self.app, self.app.circle_linked)

    def open_join(self):
        JoinCircleDialog(self.app, self.app.circle_linked)

    def edit_budget(self):
        def done(value):
            ok = self.app.circle_action(lambda circ: logic.set_circle_budget(
                circ, self.me, value))
            if ok:
                self.refresh()
                self.app.toast("Shared budget updated")
        current = self.circle["budget"]
        ask_amount(self.app, "Shared monthly budget",
                   "Budget for the whole Circle (Rs.). Enter 0 to remove it.",
                   "{:g}".format(current) if current > 0 else "", done,
                   self.accent, self.hover, allow_zero=True)

    def set_allowance(self, member_id):
        member = logic.member_by_id(self.circle, member_id)

        def done(value):
            ok = self.app.circle_action(lambda circ: logic.set_allowance(
                circ, self.me, member_id, value))
            if ok:
                self.refresh()
                self.app.toast("Allowance updated")
        current = member["allowance"]
        ask_amount(self.app, "Allowance for {}".format(member["name"]),
                   "Soft monthly spending limit (Rs.). Enter 0 for no limit.",
                   "{:g}".format(current) if current > 0 else "", done,
                   self.accent, self.hover, allow_zero=True)

    def mark_paid(self, bill_id, key):
        today = date.today()
        ok, result = self.app.circle_change(
            lambda circ: logic.mark_bill_paid(circ, bill_id, self.me, today,
                                              key), today)
        if ok:
            self.refresh()
            self.app.toast("Marked as paid and added to expenses")
        else:
            messagebox.showerror("SpendSense", result, parent=self.app)
            self.refresh()

    def remove_bill(self, bill_id):
        if not messagebox.askyesno("Remove bill", "Remove this recurring "
                                   "bill? Past payments stay in the "
                                   "expenses.", parent=self.app):
            return
        ok = self.app.circle_action(lambda circ: logic.remove_bill(
            circ, self.me, bill_id))
        if ok:
            self.refresh()

    def unlink(self):
        if not messagebox.askyesno(
                "Leave Circle", "Leave this Circle on this device?\n\nYour "
                "past entries stay in the Circle. You can join again later.",
                parent=self.app):
            return
        self.app.personal["circle_file"] = None
        if self.app.save_personal():
            self.app.circle_linked()


# ----------------------------------------------------------------------------
# Dialogs
# ----------------------------------------------------------------------------
class EntryDialog(Dialog):
    """Add a shared expense or a contribution (always tagged with who added)."""

    def __init__(self, app, kind, on_done):
        c = app.c
        accent, hover = accent_for(c, "circle")
        super().__init__(app, "Add shared expense" if kind == "expense"
                         else "Add contribution", "Add", accent=accent,
                         hover=hover)
        self.kind = kind
        self.on_done = on_done
        self.var_amount = tk.StringVar()
        self.var_cat = tk.StringVar(value=logic.EXPENSE_CATS[0])
        self.var_note = tk.StringVar()
        self.var_date = tk.StringVar(value=date.today().strftime("%d-%m-%Y"))
        tk.Label(self.body, text="Added by {}".format(app.profile["name"]),
                 bg=c["card"], fg=c["muted"], font=(c["font"], 10),
                 anchor="w").pack(fill="x", pady=(2, 0))
        self.first_focus = self.field("Amount (Rs.)", make_entry(
            self.body, self.var_amount, c, accent))
        if kind == "expense":
            self.field("Category", make_combo(self.body, self.var_cat,
                                              logic.EXPENSE_CATS, c))
        self.field("Note (optional)", make_entry(self.body, self.var_note, c,
                                                 accent))
        self.field("Date (DD-MM-YYYY)", make_entry(self.body, self.var_date,
                                                   c, accent))
        self.on_submit = self.save
        self.present()

    def save(self):
        try:
            amount = logic.parse_amount(self.var_amount.get())
            d = logic.parse_date(self.var_date.get())
        except ValueError as e:
            return str(e)
        ok, result = self.app.circle_add(self.kind, amount, self.var_cat.get(),
                                         logic.clean_note(self.var_note.get()),
                                         d)
        if not ok:
            return result
        self.on_done()
        self.app.toast("Expense added" if self.kind == "expense"
                       else "Contribution added")
        return None


class BillDialog(Dialog):
    def __init__(self, app, on_done):
        c = app.c
        accent, hover = accent_for(c, "circle")
        super().__init__(app, "Add recurring bill", "Add", accent=accent,
                         hover=hover)
        self.on_done = on_done
        self.var_name = tk.StringVar()
        self.var_amount = tk.StringVar()
        self.var_day = tk.StringVar(value="1")
        self.var_cat = tk.StringVar(value="Bills")
        self.first_focus = self.field("Bill name (e.g. Wi-Fi, Rent)",
                                      make_entry(self.body, self.var_name, c,
                                                 accent))
        self.field("Amount (Rs.)", make_entry(self.body, self.var_amount, c,
                                              accent))
        self.field("Due on day of month (1-31)",
                   make_entry(self.body, self.var_day, c, accent))
        self.field("Category", make_combo(self.body, self.var_cat,
                                          logic.EXPENSE_CATS, c))
        self.on_submit = self.save
        self.present()

    def save(self):
        try:
            name = logic.clean_name(self.var_name.get(), "Bill name", 24)
            amount = logic.parse_amount(self.var_amount.get())
        except ValueError as e:
            return str(e)
        try:
            day = int(self.var_day.get().strip())
        except ValueError:
            return "Due day must be a whole number from 1 to 31."
        me = self.app.profile["id"]
        ok, result = self.app.circle_try(lambda circ: logic.add_bill(
            circ, me, name, amount, day, self.var_cat.get(), date.today()))
        if not ok:
            return result
        self.on_done()
        self.app.toast("Bill added")
        return None


class CreateCircleDialog(Dialog):
    def __init__(self, app, on_done):
        c = app.c
        accent, hover = accent_for(c, "circle")
        super().__init__(app, "Create a Circle", "Create", accent=accent,
                         hover=hover)
        self.on_done = on_done
        self.var_name = tk.StringVar()
        self.var_budget = tk.StringVar()
        self.first_focus = self.field("Circle name (e.g. Sharma Family)",
                                      make_entry(self.body, self.var_name, c,
                                                 accent))
        self.field("Shared monthly budget in Rs. (optional)",
                   make_entry(self.body, self.var_budget, c, accent))
        tk.Label(self.body, text="You become the organizer. You can change "
                 "the budget later.", bg=c["card"], fg=c["muted"],
                 font=(c["font"], 9), anchor="w").pack(fill="x", pady=(10, 0))
        self.on_submit = self.save
        self.present()

    def save(self):
        try:
            name = logic.clean_name(self.var_name.get(), "Circle name", 24)
            text = self.var_budget.get().strip()
            budget = logic.parse_amount(text, allow_zero=True) if text else 0.0
            circle = logic.new_circle(name, self.app.profile["id"],
                                      self.app.profile["name"], budget)
            path = storage.create_circle_file(circle)
        except (ValueError, storage.StorageError) as e:
            return str(e)
        self.app.personal["circle_file"] = path
        if not self.app.save_personal():
            return "Could not save. Please try again."
        self.on_done()
        self.app.toast("Circle created")
        return None


class JoinCircleDialog(Dialog):
    def __init__(self, app, on_done):
        c = app.c
        accent, hover = accent_for(c, "circle")
        super().__init__(app, "Join a Circle", "Join", accent=accent,
                         hover=hover)
        self.on_done = on_done
        self.var_path = tk.StringVar()
        self.var_pick = tk.StringVar()
        self.found = {}
        for path, name in storage.find_circles():
            self.found["{}  ({})".format(name, os.path.basename(path))] = path
        if self.found:
            box = self.field("Circles found on this computer",
                             make_combo(self.body, self.var_pick,
                                        list(self.found), c))
            box.bind("<<ComboboxSelected>>", self.on_pick)
        self.label("Or choose a Circle file someone shared with you")
        row = tk.Frame(self.body, bg=c["card"])
        row.pack(fill="x")
        FlatButton(row, "Browse...", self.browse, c, style="soft").pack(
            side="left")
        self.path_label = tk.Label(row, text="No file chosen", bg=c["card"],
                                   fg=c["muted"], font=(c["font"], 9),
                                   anchor="w", wraplength=240, justify="left")
        self.path_label.pack(side="left", padx=12)
        self.on_submit = self.save
        self.present()

    def on_pick(self, _event=None):
        self.set_path(self.found.get(self.var_pick.get(), ""))

    def browse(self):
        path = filedialog.askopenfilename(
            parent=self, title="Choose a Circle file",
            initialdir=storage.data_dir(),
            filetypes=[("Circle file", "*.json"), ("All files", "*.*")])
        if path:
            self.set_path(path)

    def set_path(self, path):
        self.var_path.set(path)
        self.path_label.config(text=os.path.basename(path) or "No file chosen")

    def save(self):
        path = self.var_path.get()
        if not path:
            return "Please choose a Circle first."
        pid, pname = self.app.profile["id"], self.app.profile["name"]
        try:
            storage.update_circle(path, lambda circ: logic.add_member(
                circ, pid, pname))
        except (storage.StorageError, logic.CircleError) as e:
            return str(e)
        self.app.personal["circle_file"] = path
        if not self.app.save_personal():
            return "Could not save. Please try again."
        self.on_done()
        self.app.toast("You joined the Circle")
        return None
