"""
personal_view.py - "My Personal Space".

PRIVATE: shows only this person's own data (personal_<id>.json). Two tabs keep
the screen uncluttered:   Overview  |  History
Adding or editing happens in a pop-up, not on the main screen.
"""
import tkinter as tk
from datetime import date
from tkinter import messagebox

import logic
from theme import CAT_COLORS, accent_for, level_color
from widgets import (Card, Dialog, Donut, FlatButton, ProgressBar, Segmented,
                     TabBar, Table, ask_amount, make_combo, make_entry,
                     stat_card)


class PersonalSpace(tk.Frame):
    def __init__(self, parent, app):
        c = app.c
        super().__init__(parent, bg=c["bg"])
        self.app = app
        self.c = c
        self.accent, self.hover = accent_for(c, "personal")

        # ---- header: greeting + main actions
        head = tk.Frame(self, bg=c["bg"])
        head.pack(fill="x", padx=32, pady=(24, 0))
        texts = tk.Frame(head, bg=c["bg"])
        texts.pack(side="left")
        self.greeting = tk.Label(texts, text="", bg=c["bg"], fg=c["text"],
                                 font=(c["font"], 20, "bold"), anchor="w")
        self.greeting.pack(anchor="w")
        tk.Label(texts, text="Private. Only you can see this space.",
                 bg=c["bg"], fg=c["muted"], font=(c["font"], 10)).pack(
            anchor="w")
        FlatButton(head, "+  Add", self.open_add, c, style="primary",
                   accent=self.accent, hover=self.hover, surface=c["bg"],
                   padx=20).pack(side="right")
        FlatButton(head, "Set budget", self.set_budget, c, style="soft",
                   surface=c["bg"]).pack(side="right", padx=(0, 10))

        # ---- tabs
        self.tabs = TabBar(self, [("overview", "Overview"),
                                  ("history", "History")],
                           self.show_page, c, self.accent, "overview",
                           c["bg"])
        self.tabs.pack(fill="x", padx=32, pady=(14, 0))
        tk.Frame(self, height=1, bg=c["border"]).pack(fill="x", padx=32)

        # ---- pages stacked on top of each other (switching never flickers)
        self.stack = tk.Frame(self, bg=c["bg"])
        self.stack.pack(fill="both", expand=True, padx=32, pady=18)
        self.stack.grid_rowconfigure(0, weight=1)
        self.stack.grid_columnconfigure(0, weight=1)
        self.pages = {"overview": self.build_overview(),
                      "history": self.build_history()}
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")
        self.show_page("overview")

    def show_page(self, key):
        self.pages[key].tkraise()
        self.tabs.select(key)

    # ------------------------------------------------------------ overview
    def build_overview(self):
        c = self.c
        page = tk.Frame(self.stack, bg=c["bg"])
        for i in range(3):
            page.grid_columnconfigure(i, weight=1, uniform="col")

        self.stats = []
        for i, title in enumerate(["Balance (all time)", "Income this month",
                                   "Spent this month"]):
            card, value, sub = stat_card(page, c, title)
            card.grid(row=0, column=i, sticky="nsew",
                      padx=(0 if i == 0 else 14, 0))
            self.stats.append((value, sub))

        # budget card
        bud = Card(page, c, padx=20, pady=16)
        bud.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(14, 0),
                 padx=(0, 14))
        tk.Label(bud, text="Monthly budget", bg=c["card"], fg=c["muted"],
                 font=(c["font"], 9), anchor="w").pack(fill="x")
        self.bud_big = tk.Label(bud, text="", bg=c["card"], fg=c["text"],
                                font=(c["font"], 18, "bold"), anchor="w")
        self.bud_big.pack(fill="x", pady=(2, 0))
        self.bud_sub = tk.Label(bud, text="", bg=c["card"], fg=c["muted"],
                                font=(c["font"], 10), anchor="w")
        self.bud_sub.pack(fill="x")
        self.bud_bar = ProgressBar(bud, c, height=10)
        self.bud_bar.pack(fill="x", pady=(12, 0))
        self.bud_alert = tk.Label(bud, text="", bg=c["card"], fg=c["muted"],
                                  font=(c["font"], 10, "bold"), anchor="w")
        self.bud_alert.pack(fill="x", pady=(8, 0))

        # recent activity
        rec = Card(page, c, padx=20, pady=16)
        rec.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(14, 0),
                 padx=(0, 14))
        tk.Label(rec, text="Recent activity", bg=c["card"], fg=c["text"],
                 font=(c["font"], 11, "bold"), anchor="w").pack(fill="x")
        self.recent = tk.Frame(rec, bg=c["card"])
        self.recent.pack(fill="both", expand=True, pady=(6, 0))

        # donut
        don = Card(page, c, padx=20, pady=16)
        don.grid(row=1, column=2, rowspan=2, sticky="nsew", pady=(14, 0))
        tk.Label(don, text="Where it went this month", bg=c["card"],
                 fg=c["text"], font=(c["font"], 11, "bold"),
                 anchor="w").pack(fill="x")
        self.donut = Donut(don, c)
        self.donut.pack(pady=(10, 6))
        self.legend = tk.Frame(don, bg=c["card"])
        self.legend.pack(fill="x")

        page.grid_rowconfigure(2, weight=1)
        return page

    # ------------------------------------------------------------- history
    def build_history(self):
        c = self.c
        page = tk.Frame(self.stack, bg=c["bg"])
        card = Card(page, c, padx=20, pady=16)
        card.pack(fill="both", expand=True)

        top = tk.Frame(card, bg=c["card"])
        top.pack(fill="x", pady=(0, 10))
        tk.Label(top, text="All transactions", bg=c["card"], fg=c["text"],
                 font=(c["font"], 11, "bold")).pack(side="left")
        self.var_search = tk.StringVar()
        self.var_search.trace_add("write", lambda *a: self.fill_table())
        box = make_entry(top, self.var_search, c, self.accent)
        box.pack(side="right", ipady=4)
        tk.Label(top, text="Search", bg=c["card"], fg=c["muted"],
                 font=(c["font"], 10)).pack(side="right", padx=(0, 8))

        foot = tk.Frame(card, bg=c["card"])
        foot.pack(side="bottom", fill="x", pady=(12, 0))
        FlatButton(foot, "Edit", self.open_edit, c, style="soft").pack(
            side="left")
        FlatButton(foot, "Delete", self.delete_selected, c,
                   style="danger").pack(side="left", padx=(8, 0))
        self.count_label = tk.Label(foot, text="", bg=c["card"], fg=c["muted"],
                                    font=(c["font"], 9))
        self.count_label.pack(side="right")

        self.table = Table(card, c, [
            ("date", "DATE", 110, "w", False),
            ("type", "TYPE", 90, "w", False),
            ("category", "CATEGORY", 140, "w", False),
            ("note", "NOTE", 280, "w", True),
            ("shared", "CIRCLE", 80, "w", False),
            ("amount", "AMOUNT", 130, "e", False)], height=6)
        self.table.pack(fill="both", expand=True)
        self.table.tree.tag_configure("income", foreground=c["green"])
        self.table.tree.bind("<Double-1>", self.on_double_click)
        return page

    # ------------------------------------------------------------- refresh
    def refresh(self):
        c = self.c
        p = self.app.personal
        today = date.today()
        txns = p["transactions"]
        self.greeting.config(text="{}, {}".format(
            logic.greeting(), self.app.profile["name"]))

        income_all = sum(t["amount"] for t in txns if t["type"] == "income")
        spent_all = sum(t["amount"] for t in txns if t["type"] == "expense")
        balance = income_all - spent_all
        inc_m, exp_m, by_cat = logic.personal_month_totals(
            txns, today.year, today.month)

        (v0, s0), (v1, s1), (v2, s2) = self.stats
        v0.config(text=logic.money_short(balance),
                  fg=c["green"] if balance >= 0 else c["red"])
        s0.config(text="Income minus expenses")
        v1.config(text=logic.money_short(inc_m))
        s1.config(text="{} {}".format(logic.MONTHS[today.month - 1], today.year))
        v2.config(text=logic.money_short(exp_m))

        budget = p["budget"]
        if budget <= 0:
            s2.config(text="No budget set")
            self.bud_big.config(text="No budget yet", fg=c["text"])
            self.bud_sub.config(text="Tap 'Set budget' to track your month.")
            self.bud_bar.set(0, c["green"])
            self.bud_alert.config(text="")
        else:
            level = logic.budget_level(exp_m, budget)
            color = level_color(c, level)
            pct = logic.percent_used(exp_m, budget)
            s2.config(text="{:.0f}% of budget".format(pct))
            if exp_m > budget:
                self.bud_big.config(text="Over by {}".format(
                    logic.money_short(exp_m - budget)), fg=color)
            else:
                self.bud_big.config(text="{} left".format(
                    logic.money_short(budget - exp_m)), fg=c["text"])
            self.bud_sub.config(text="{} of {} spent  -  {:.0f}% used".format(
                logic.money_short(exp_m), logic.money_short(budget), pct))
            self.bud_bar.set(pct, color)
            alert = ["", "You have used over 80% of your budget.",
                     "You have exceeded your budget."][level]
            self.bud_alert.config(text=alert, fg=color)

        self.fill_donut(by_cat, exp_m)
        self.fill_recent()
        self.fill_table()

    def fill_donut(self, by_cat, total):
        c = self.c
        self.donut.set(by_cat, CAT_COLORS, "Spent",
                       logic.money_short(total), "No spending\nthis month")
        for child in self.legend.winfo_children():
            child.destroy()
        ordered = sorted(by_cat.items(), key=lambda p: p[1], reverse=True)
        rows = [(n, a, CAT_COLORS.get(n, c["muted"])) for n, a in ordered[:4]]
        rest = sum(a for _, a in ordered[4:])
        if rest > 0:
            rows.append(("Others", rest, c["faint"]))
        for name, amount, color in rows:
            row = tk.Frame(self.legend, bg=c["card"])
            row.pack(fill="x", pady=2)
            dot = tk.Canvas(row, width=10, height=10, bg=c["card"],
                            highlightthickness=0)
            dot.pack(side="left")
            dot.create_oval(1, 1, 9, 9, fill=color, outline="")
            tk.Label(row, text=name, bg=c["card"], fg=c["text"],
                     font=(c["font"], 9)).pack(side="left", padx=8)
            tk.Label(row, text="{:.0f}%".format(amount / total * 100.0),
                     bg=c["card"], fg=c["muted"],
                     font=(c["font"], 9)).pack(side="right")

    def fill_recent(self):
        c = self.c
        for child in self.recent.winfo_children():
            child.destroy()
        txns = sorted(self.app.personal["transactions"],
                      key=lambda t: (t["date"], t["id"]), reverse=True)[:3]
        if not txns:
            tk.Label(self.recent, text="Nothing yet. Tap  + Add  to record "
                     "your first transaction.", bg=c["card"], fg=c["muted"],
                     font=(c["font"], 10), anchor="w").pack(fill="x", pady=8)
            return
        for t in txns:
            income = t["type"] == "income"
            row = tk.Frame(self.recent, bg=c["card"])
            row.pack(fill="x", pady=4)
            dot = tk.Canvas(row, width=10, height=10, bg=c["card"],
                            highlightthickness=0)
            dot.pack(side="left")
            dot.create_oval(1, 1, 9, 9, fill=c["green"] if income else c["red"],
                            outline="")
            tk.Label(row, text=(t["note"] or t["category"])[:32],
                     bg=c["card"], fg=c["text"],
                     font=(c["font"], 10)).pack(side="left", padx=10)
            tk.Label(row, text=t["category"], bg=c["card"], fg=c["muted"],
                     font=(c["font"], 9)).pack(side="left")
            tk.Label(row, text="{}{}".format("+" if income else "-",
                                             logic.money_short(t["amount"])),
                     bg=c["card"], fg=c["green"] if income else c["text"],
                     font=(c["font"], 10, "bold")).pack(side="right")

    def fill_table(self):
        needle = self.var_search.get().strip().lower()
        rows = []
        txns = sorted(self.app.personal["transactions"],
                      key=lambda t: (t["date"], t["id"]), reverse=True)
        for t in txns:
            d = date.fromisoformat(t["date"]).strftime("%d-%m-%Y")
            kind = "Income" if t["type"] == "income" else "Expense"
            if needle and needle not in " ".join(
                    [t["note"], t["category"], kind, d]).lower():
                continue
            sign = "+" if t["type"] == "income" else "-"
            rows.append((str(t["id"]),
                         (d, kind, t["category"], t["note"],
                          "Shared" if t["shared"] else "",
                          "{}{:,.2f}".format(sign, t["amount"])),
                         ("income",) if t["type"] == "income" else ()))
        self.table.set_rows(rows)
        self.count_label.config(text="{} transaction{}".format(
            len(rows), "" if len(rows) == 1 else "s"))

    # ------------------------------------------------------------- actions
    def after_change(self):
        self.refresh()

    def open_add(self):
        TransactionDialog(self.app, None, self.after_change)

    def selected_txn(self):
        iid = self.table.selected()
        if iid is None:
            self.app.toast("Select a transaction in the list first.")
            return None
        for t in self.app.personal["transactions"]:
            if t["id"] == int(iid):
                return t
        return None

    def open_edit(self):
        t = self.selected_txn()
        if t is not None:
            TransactionDialog(self.app, t, self.after_change)

    def on_double_click(self, event):
        if self.table.tree.identify_row(event.y):
            self.open_edit()

    def delete_selected(self):
        t = self.selected_txn()
        if t is None:
            return
        text = "Delete this transaction?\n\n{}  -  {}".format(
            t["note"] or t["category"], logic.money(t["amount"]))
        if t["shared"]:
            text += ("\n\nIt was also shared to your Circle. The Circle copy "
                     "will stay there.")
        if not messagebox.askyesno("Delete transaction", text,
                                   parent=self.app):
            return
        self.app.personal["transactions"].remove(t)
        if self.app.save_personal():
            self.refresh()
            self.app.toast("Transaction deleted")

    def set_budget(self):
        current = self.app.personal["budget"]

        def done(value):
            self.app.personal["budget"] = value
            if self.app.save_personal():
                self.refresh()
                self.app.toast("Budget updated")

        ask_amount(self.app, "Monthly budget",
                   "Your personal monthly budget (Rs.). Enter 0 to remove it.",
                   "{:g}".format(current) if current > 0 else "", done,
                   self.accent, self.hover, allow_zero=True)


class TransactionDialog(Dialog):
    """Add or edit a personal transaction (with the 'Also add to Circle' box)."""

    def __init__(self, app, editing, on_done):
        c = app.c
        accent, hover = accent_for(c, "personal")
        super().__init__(app, "Edit transaction" if editing else "Add transaction",
                         "Save", accent=accent, hover=hover)
        self.editing = editing
        self.on_done = on_done
        kind = "Income" if editing and editing["type"] == "income" else "Expense"
        self.var_type = tk.StringVar(value=kind)
        self.var_amount = tk.StringVar(
            value="{:.2f}".format(editing["amount"]) if editing else "")
        self.var_cat = tk.StringVar()
        self.var_note = tk.StringVar(value=editing["note"] if editing else "")
        d = date.fromisoformat(editing["date"]) if editing else date.today()
        self.var_date = tk.StringVar(value=d.strftime("%d-%m-%Y"))
        self.var_push = tk.BooleanVar(value=False)

        self.label("Type")
        self.type_ctl = Segmented(self.body, [("Expense", "Expense"),
                                              ("Income", "Income")],
                                  self.on_type, c, accent, kind)
        self.type_ctl.pack(anchor="w")
        self.first_focus = self.field("Amount (Rs.)",
                                      make_entry(self.body, self.var_amount,
                                                 c, accent))
        self.cat_box = self.field("Category",
                                  make_combo(self.body, self.var_cat, [], c))
        self.field("Note (optional)",
                   make_entry(self.body, self.var_note, c, accent))
        self.field("Date (DD-MM-YYYY)",
                   make_entry(self.body, self.var_date, c, accent))

        # Privacy toggle: only for NEW expenses and only if a Circle is linked
        self.push_holder = tk.Frame(self.body, bg=c["card"])
        self.push_holder.pack(fill="x")
        self.push_box = tk.Checkbutton(
            self.push_holder, text="Also add to Circle", variable=self.var_push,
            bg=c["card"], fg=c["text"], activebackground=c["card"],
            activeforeground=c["text"], selectcolor=c["card"],
            font=(c["font"], 10, "bold"), anchor="w", cursor="hand2",
            highlightthickness=0, bd=0)
        self.push_hint = tk.Label(
            self.push_holder,
            text="Off by default. Your personal expenses stay private.",
            bg=c["card"], fg=c["muted"], font=(c["font"], 9), anchor="w")

        self.update_categories(editing["category"] if editing else None)
        self.update_push_box()
        self.on_submit = self.save
        self.present()

    def on_type(self, key):
        self.var_type.set(key)
        self.update_categories(None)
        self.update_push_box()

    def update_categories(self, preferred):
        cats = (logic.INCOME_CATS if self.var_type.get() == "Income"
                else logic.EXPENSE_CATS)
        self.cat_box.config(values=cats)
        if preferred in cats:
            self.var_cat.set(preferred)
        elif self.var_cat.get() not in cats:
            self.var_cat.set(cats[0])

    def update_push_box(self):
        can_push = (self.editing is None and self.var_type.get() == "Expense"
                    and self.app.circle_path())
        if can_push:
            self.push_box.pack(anchor="w", pady=(14, 0))
            self.push_hint.pack(anchor="w")
        else:
            self.var_push.set(False)
            self.push_box.pack_forget()
            self.push_hint.pack_forget()

    def save(self):
        try:
            amount = logic.parse_amount(self.var_amount.get())
            d = logic.parse_date(self.var_date.get())
        except ValueError as e:
            return str(e)
        kind = "income" if self.var_type.get() == "Income" else "expense"
        record = {"type": kind, "amount": amount,
                  "category": self.var_cat.get(),
                  "note": logic.clean_note(self.var_note.get()),
                  "date": d.isoformat()}
        ok = self.app.save_personal_txn(
            record, self.editing["id"] if self.editing else None,
            self.var_push.get())
        if not ok:
            return "Could not save. Please try again."
        self.on_done()
        self.app.toast("Changes saved" if self.editing else "Transaction added")
        return None
