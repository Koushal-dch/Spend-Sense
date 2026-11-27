"""
logic.py - the "brain" of SpendSense.

Everything here is plain Python: NO Tkinter and NO file access. That makes it
easy to test and easy to explain in a viva:

    * validation      parse_amount, parse_date, clean_name
    * personal rules  personal_month_totals, budget_level
    * Circle rules    add / delete entries, budget, allowance, bills
    * reports         report_text, write_export (CSV / TXT)

A "circle" is a dictionary (see storage.py for the full schema). Functions
that change a circle modify it in place; storage.update_circle() loads the
file, calls one of these functions and saves the result.
"""

import calendar
import csv
import math
import os
import re
from datetime import date, datetime

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
EXPENSE_CATS = ["Food", "Groceries", "Rent", "Bills", "Transport",
                "Shopping", "Health", "Education", "Entertainment", "Other"]
INCOME_CATS = ["Allowance", "Salary", "Scholarship", "Gift", "Other Income"]
CONTRIBUTION = "Contribution"          # category used for contributions
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

MAX_AMOUNT = 1_000_000_000
WARN_RATIO = 0.8                       # "approaching" = 80% of a limit
NOTE_LEN = 60
MAX_BILLS = 12


class CircleError(Exception):
    """A Circle rule was broken. The message is shown to the user."""


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def money(x):
    return "Rs. {:,.2f}".format(x)


def money_short(x):
    """'Rs. 1,200' for whole numbers, 'Rs. 99.50' otherwise (cleaner UI)."""
    if abs(x - round(x)) < 0.005:
        return "Rs. {:,.0f}".format(x)
    return money(x)


def greeting(now=None):
    hour = (now or datetime.now()).hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def month_key(year, month):
    return "{:04d}-{:02d}".format(year, month)


def next_month(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)


def prev_month(year, month):
    return (year - 1, 12) if month == 1 else (year, month - 1)


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "user"


# ----------------------------------------------------------------------------
# Validation (raise ValueError with a friendly message)
# ----------------------------------------------------------------------------
def parse_amount(text, allow_zero=False):
    t = text.strip().replace(",", "")
    if not t:
        raise ValueError("Please enter an amount.")
    try:
        value = float(t)
    except ValueError:
        raise ValueError("Amount must be a number, e.g. 250 or 99.50") from None
    if not math.isfinite(value):
        raise ValueError("Amount must be a number, e.g. 250 or 99.50")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError("Amount cannot be negative." if allow_zero
                         else "Amount must be greater than 0.")
    if value > MAX_AMOUNT:
        raise ValueError("Amount is too large.")
    value = round(value, 2)
    if value == 0 and not allow_zero:
        raise ValueError("Amount must be at least 0.01.")
    return value


def parse_date(text):
    t = text.strip().replace("/", "-").replace(".", "-")
    try:
        d = datetime.strptime(t, "%d-%m-%Y").date()
    except ValueError:
        raise ValueError("Date must be DD-MM-YYYY, e.g. 14-11-2026.") from None
    if d.year < 1900 or d.year > 2100:
        raise ValueError("Year must be between 1900 and 2100.")
    return d


def clean_name(text, what="Name", max_len=20):
    t = " ".join(text.split())
    if not t:
        raise ValueError("{} cannot be empty.".format(what))
    if len(t) > max_len:
        raise ValueError("{} must be at most {} characters.".format(
            what, max_len))
    if any(ord(ch) < 32 for ch in t):
        raise ValueError("{} contains invalid characters.".format(what))
    return t


def clean_note(text):
    return " ".join(text.split())[:NOTE_LEN]


# ----------------------------------------------------------------------------
# Budget levels (used for both personal and Circle budgets / allowances)
# ----------------------------------------------------------------------------
def budget_level(spent, limit):
    """0 = fine (green), 1 = over 80% (yellow), 2 = exceeded (red)."""
    if limit <= 0:
        return 0
    if spent > limit:
        return 2
    if spent >= limit * WARN_RATIO:
        return 1
    return 0


def percent_used(spent, limit):
    return spent / limit * 100.0 if limit > 0 else 0.0


# ----------------------------------------------------------------------------
# PERSONAL space
# ----------------------------------------------------------------------------
def personal_month_totals(transactions, year, month):
    """Returns (income, expense, {category: expense_total}) for one month."""
    income = 0.0
    expense = 0.0
    by_cat = {}
    for t in transactions:
        d = date.fromisoformat(t["date"])
        if d.year != year or d.month != month:
            continue
        if t["type"] == "income":
            income += t["amount"]
        else:
            expense += t["amount"]
            by_cat[t["category"]] = by_cat.get(t["category"], 0.0) + t["amount"]
    return round(income, 2), round(expense, 2), by_cat


# ----------------------------------------------------------------------------
# CIRCLE: members and permissions
# ----------------------------------------------------------------------------
def new_circle(name, organizer_id, organizer_name, budget=0.0):
    return {
        "version": 1,
        "name": name,
        "organizer": organizer_id,
        "budget": budget,
        "members": [{"id": organizer_id, "name": organizer_name,
                     "allowance": 0.0}],
        "transactions": [],
        "bills": [],
        "next_id": 1,
        "next_bill_id": 1,
    }


def member_by_id(circle, member_id):
    for m in circle["members"]:
        if m["id"] == member_id:
            return m
    return None


def member_name(circle, member_id):
    m = member_by_id(circle, member_id)
    return m["name"] if m else "Former member"


def is_organizer(circle, member_id):
    return circle["organizer"] == member_id


def _require_organizer(circle, member_id):
    if not is_organizer(circle, member_id):
        raise CircleError("Only the Circle organizer can do this.")


def _require_member(circle, member_id):
    if member_by_id(circle, member_id) is None:
        raise CircleError("You are not a member of this Circle.")


def add_member(circle, member_id, name):
    """Adds a member (or returns the existing one). Display names are unique."""
    existing = member_by_id(circle, member_id)
    if existing:
        return existing
    taken = {m["name"].lower() for m in circle["members"]}
    final = name
    n = 2
    while final.lower() in taken:
        final = "{} ({})".format(name, n)
        n += 1
    member = {"id": member_id, "name": final, "allowance": 0.0}
    circle["members"].append(member)
    return member


# ----------------------------------------------------------------------------
# CIRCLE: entries (expenses and contributions)
# ----------------------------------------------------------------------------
def add_circle_txn(circle, kind, member_id, amount, category, note, d):
    """kind is 'expense' or 'contribution'. Every entry records WHO added it."""
    if kind not in ("expense", "contribution"):
        raise CircleError("Unknown entry type.")
    _require_member(circle, member_id)
    if not (0 < amount <= MAX_AMOUNT):
        raise CircleError("Amount must be greater than 0.")
    if kind == "contribution":
        category = CONTRIBUTION
    elif category not in EXPENSE_CATS:
        raise CircleError("Please choose a category.")
    txn = {"id": circle["next_id"], "kind": kind, "member": member_id,
           "amount": round(amount, 2), "category": category,
           "note": clean_note(note), "date": d.isoformat()}
    circle["next_id"] += 1
    circle["transactions"].append(txn)
    return txn


def delete_circle_txn(circle, tx_id, by_member):
    """You may delete your own entries; the organizer may delete any."""
    for i, t in enumerate(circle["transactions"]):
        if t["id"] == tx_id:
            if t["member"] != by_member and not is_organizer(circle, by_member):
                raise CircleError("You can only delete your own entries.")
            del circle["transactions"][i]
            return
    raise CircleError("That entry no longer exists.")


# ----------------------------------------------------------------------------
# CIRCLE: shared budget and allowance (organizer only)
# ----------------------------------------------------------------------------
def set_circle_budget(circle, by_member, amount):
    _require_organizer(circle, by_member)
    if not (0 <= amount <= MAX_AMOUNT):
        raise CircleError("Invalid budget.")
    circle["budget"] = round(amount, 2)


def set_allowance(circle, by_member, member_id, amount):
    """Soft monthly spending limit for one member (0 = no limit)."""
    _require_organizer(circle, by_member)
    m = member_by_id(circle, member_id)
    if m is None:
        raise CircleError("That member does not exist.")
    if not (0 <= amount <= MAX_AMOUNT):
        raise CircleError("Invalid allowance.")
    m["allowance"] = round(amount, 2)


# ----------------------------------------------------------------------------
# CIRCLE: recurring bills
# ----------------------------------------------------------------------------
def add_bill(circle, by_member, name, amount, due_day, category, today):
    _require_organizer(circle, by_member)
    if len(circle["bills"]) >= MAX_BILLS:
        raise CircleError("A Circle can have at most {} bills.".format(MAX_BILLS))
    if not (0 < amount <= MAX_AMOUNT):
        raise CircleError("Amount must be greater than 0.")
    if not (1 <= due_day <= 31):
        raise CircleError("Due day must be between 1 and 31.")
    if category not in EXPENSE_CATS:
        raise CircleError("Please choose a category.")
    bill = {"id": circle["next_bill_id"], "name": name,
            "amount": round(amount, 2), "due_day": int(due_day),
            "category": category, "last_paid": "",
            "created": today.isoformat()}
    circle["next_bill_id"] += 1
    circle["bills"].append(bill)
    return bill


def remove_bill(circle, by_member, bill_id):
    _require_organizer(circle, by_member)
    for i, b in enumerate(circle["bills"]):
        if b["id"] == bill_id:
            del circle["bills"][i]
            return
    raise CircleError("That bill no longer exists.")


def due_date_for(bill, year, month):
    """Due day, clamped to the month length (31st -> 30th / 28th)."""
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(int(bill["due_day"]), last))


def bill_occurrence(bill, today, window=7):
    """
    The earliest UNPAID due date of a bill.
    Returns (month_key, due_date, status) where status is one of
    'overdue', 'today', 'soon' (within `window` days) or 'upcoming'.
    """
    try:
        created = date.fromisoformat(bill.get("created") or "")
    except ValueError:
        created = date.min
    paid = bill.get("last_paid") or ""
    y, m = today.year, today.month
    for _ in range(3):
        key = month_key(y, m)
        due = due_date_for(bill, y, m)
        if not (paid and paid >= key) and due >= created:
            break
        y, m = next_month(y, m)
    if due < today:
        status = "overdue"
    elif due == today:
        status = "today"
    elif (due - today).days <= window:
        status = "soon"
    else:
        status = "upcoming"
    return key, due, status


def bills_due(circle, today, window=7):
    """Bills that need attention now: [(bill, due_date, status), ...]."""
    result = []
    for bill in circle["bills"]:
        key, due, status = bill_occurrence(bill, today, window)
        if status != "upcoming":
            result.append((bill, due, status))
    result.sort(key=lambda item: item[1])
    return result


def mark_bill_paid(circle, bill_id, member_id, today, expected_key):
    """
    One click: logs the bill as a Circle expense AND remembers it is paid.
    `expected_key` stops a double click from paying next month's bill too.
    """
    for bill in circle["bills"]:
        if bill["id"] == bill_id:
            key, _due, _status = bill_occurrence(bill, today)
            if key != expected_key:
                raise CircleError("This bill is already marked as paid.")
            who = member_name(circle, member_id)
            note = "{} - paid by {}".format(bill["name"], who)
            txn = add_circle_txn(circle, "expense", member_id, bill["amount"],
                                 bill["category"], note, today)
            bill["last_paid"] = key
            return txn
    raise CircleError("That bill no longer exists.")


# ----------------------------------------------------------------------------
# CIRCLE: monthly numbers, alerts, filtering
# ----------------------------------------------------------------------------
def _in_month(t, year, month):
    d = date.fromisoformat(t["date"])
    return d.year == year and d.month == month


def circle_month_stats(circle, year, month):
    """Totals for one month, overall and per member."""
    by_member = {m["id"]: {"spent": 0.0, "contributed": 0.0}
                 for m in circle["members"]}
    by_cat = {}
    spent = 0.0
    contributed = 0.0
    for t in circle["transactions"]:
        if not _in_month(t, year, month):
            continue
        slot = by_member.setdefault(t["member"],
                                    {"spent": 0.0, "contributed": 0.0})
        if t["kind"] == "expense":
            spent += t["amount"]
            slot["spent"] += t["amount"]
            by_cat[t["category"]] = by_cat.get(t["category"], 0.0) + t["amount"]
        else:
            contributed += t["amount"]
            slot["contributed"] += t["amount"]
    for slot in by_member.values():
        slot["spent"] = round(slot["spent"], 2)
        slot["contributed"] = round(slot["contributed"], 2)
    return {"spent": round(spent, 2), "contributed": round(contributed, 2),
            "by_cat": by_cat, "by_member": by_member}


def alert_levels(circle, member_id, year, month):
    """Warning level of the Circle budget and of this member's allowance."""
    stats = circle_month_stats(circle, year, month)
    member = member_by_id(circle, member_id)
    allowance_level = 0
    if member:
        mine = stats["by_member"].get(member_id, {"spent": 0.0})["spent"]
        allowance_level = budget_level(mine, member["allowance"])
    return {"circle": budget_level(stats["spent"], circle["budget"]),
            "allowance": allowance_level}


_ALERT_TEXT = {
    ("circle", 1): "The Circle has used over 80% of this month's shared budget.",
    ("circle", 2): "The Circle's shared budget for this month has been exceeded.",
    ("allowance", 1): "You have used over 80% of your allowance this month.",
    ("allowance", 2): "You have gone over your allowance for this month.",
}


def alert_messages(before, after):
    """Messages for every limit that just moved to a worse level."""
    out = []
    for key in ("circle", "allowance"):
        if after[key] > before[key]:
            out.append(_ALERT_TEXT[(key, after[key])])
    return out


def filter_circle(circle, year, month, member_id=None, category=None):
    """Entries of one month, newest first; optional member / category filter."""
    rows = []
    for t in circle["transactions"]:
        if not _in_month(t, year, month):
            continue
        if member_id and t["member"] != member_id:
            continue
        if category and not (t["kind"] == "expense" and t["category"] == category):
            continue
        rows.append(t)
    rows.sort(key=lambda t: (t["date"], t["id"]), reverse=True)
    return rows


# ----------------------------------------------------------------------------
# CIRCLE: export (never contains any personal data)
# ----------------------------------------------------------------------------
def report_text(circle, year, month):
    stats = circle_month_stats(circle, year, month)
    budget = circle["budget"]
    label = "{} {}".format(MONTHS[month - 1], year)
    out = []
    out.append("SPENDSENSE - CIRCLE MONTHLY REPORT")
    out.append("=" * 62)
    out.append("Circle     : {}".format(circle["name"]))
    out.append("Month      : {}".format(label))
    out.append("Generated  : {}".format(date.today().strftime("%d-%m-%Y")))
    out.append("")
    out.append("SUMMARY")
    out.append("-" * 62)
    out.append("Shared budget      : {}".format(
        money(budget) if budget > 0 else "not set"))
    out.append("Total spent        : {}".format(money(stats["spent"])))
    if budget > 0:
        out.append("Remaining          : {}".format(
            money(budget - stats["spent"])))
        out.append("Budget used        : {:.0f}%".format(
            percent_used(stats["spent"], budget)))
    out.append("Total contributed  : {}".format(money(stats["contributed"])))
    out.append("")
    out.append("SPENDING BY CATEGORY")
    out.append("-" * 62)
    if stats["by_cat"]:
        for cat, total in sorted(stats["by_cat"].items(),
                                 key=lambda p: p[1], reverse=True):
            out.append("{:<20}{:>18}   {:>4.0f}%".format(
                cat, money(total), total / stats["spent"] * 100.0))
    else:
        out.append("No expenses this month.")
    out.append("")
    out.append("BY MEMBER")
    out.append("-" * 62)
    out.append("{:<16}{:>15}{:>15}{:>15}".format(
        "Member", "Contributed", "Spent", "Allowance"))
    for m in circle["members"]:
        s = stats["by_member"].get(m["id"], {"spent": 0.0, "contributed": 0.0})
        out.append("{:<16}{:>15,.2f}{:>15,.2f}{:>15}".format(
            m["name"], s["contributed"], s["spent"],
            "{:,.2f}".format(m["allowance"]) if m["allowance"] > 0 else "-"))
    out.append("")
    out.append("ALL ENTRIES")
    out.append("-" * 62)
    rows = sorted((t for t in circle["transactions"]
                   if _in_month(t, year, month)),
                  key=lambda t: (t["date"], t["id"]))
    if not rows:
        out.append("No entries this month.")
    for t in rows:
        d = date.fromisoformat(t["date"]).strftime("%d-%m-%Y")
        sign = "+" if t["kind"] == "contribution" else "-"
        out.append("{}  {:<12} {:<13}{}{:>13,.2f}  {}".format(
            d, member_name(circle, t["member"])[:12], t["category"][:13],
            sign, t["amount"], t["note"]))
    return "\n".join(out) + "\n"


def write_csv(circle, year, month, path):
    stats = circle_month_stats(circle, year, month)
    rows = sorted((t for t in circle["transactions"]
                   if _in_month(t, year, month)),
                  key=lambda t: (t["date"], t["id"]))
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Circle", circle["name"], "Month",
                    "{} {}".format(MONTHS[month - 1], year)])
        w.writerow([])
        w.writerow(["Date", "Member", "Type", "Category", "Note", "Amount (Rs.)"])
        for t in rows:
            w.writerow([date.fromisoformat(t["date"]).strftime("%d-%m-%Y"),
                        member_name(circle, t["member"]), t["kind"].title(),
                        t["category"], t["note"], "{:.2f}".format(t["amount"])])
        w.writerow([])
        w.writerow(["Member", "Contributed (Rs.)", "Spent (Rs.)",
                    "Allowance (Rs.)"])
        for m in circle["members"]:
            s = stats["by_member"].get(m["id"],
                                       {"spent": 0.0, "contributed": 0.0})
            w.writerow([m["name"], "{:.2f}".format(s["contributed"]),
                        "{:.2f}".format(s["spent"]),
                        "{:.2f}".format(m["allowance"]) if m["allowance"] > 0
                        else ""])
        w.writerow([])
        w.writerow(["Shared budget (Rs.)", "{:.2f}".format(circle["budget"])])
        w.writerow(["Total spent (Rs.)", "{:.2f}".format(stats["spent"])])
        w.writerow(["Total contributed (Rs.)",
                    "{:.2f}".format(stats["contributed"])])


def write_export(circle, year, month, path):
    """Saves a .txt report or a .csv file depending on the file extension."""
    if os.path.splitext(path)[1].lower() == ".txt":
        with open(path, "w", encoding="utf-8") as f:
            f.write(report_text(circle, year, month))
    else:
        write_csv(circle, year, month, path)
