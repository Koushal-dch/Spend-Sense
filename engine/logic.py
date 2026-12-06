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
import hashlib
import hmac
import math
import re
import secrets
from decimal import Decimal, InvalidOperation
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
SCHEMA_VERSION = 2
PIN_ITERATIONS = 310_000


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
        "version": SCHEMA_VERSION,
        "name": name,
        "organizer": organizer_id,
        "budget": budget,
        "members": [{"id": organizer_id, "name": organizer_name,
                     "allowance": 0.0}],
        "transactions": [],
        "bills": [],
        "next_id": 1,
        "next_bill_id": 1,
        "budget_history": {},
        "settlements": [],
        "activity": [],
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
    circle_activity(circle, member_id, "Member joined")
    return member


# ----------------------------------------------------------------------------
# CIRCLE: entries (expenses and contributions)
# ----------------------------------------------------------------------------
def valid_category(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 80 and bool(value.strip())


def add_circle_txn(circle, kind, member_id, amount, category, note, d):
    """kind is 'expense' or 'contribution'. Every entry records WHO added it."""
    if kind not in ("expense", "contribution"):
        raise CircleError("Unknown entry type.")
    _require_member(circle, member_id)
    if not (0 < amount <= MAX_AMOUNT):
        raise CircleError("Amount must be greater than 0.")
    if kind == "contribution":
        category = CONTRIBUTION
    elif not valid_category(category):
        raise CircleError("Please choose a category.")
    txn = {"id": circle["next_id"], "kind": kind, "member": member_id,
           "amount": round(amount, 2), "category": category,
           "note": clean_note(note), "date": d.isoformat()}
    circle["next_id"] += 1
    circle["transactions"].append(txn)
    circle_activity(circle, member_id, "Expense added" if kind == "expense"
                    else "Contribution added", txn["id"])
    return txn


def delete_circle_txn(circle, tx_id, by_member):
    """You may delete your own entries; the organizer may delete any."""
    _require_member(circle, by_member)
    for i, t in enumerate(circle["transactions"]):
        if t["id"] == tx_id:
            if t["member"] != by_member and not is_organizer(circle, by_member):
                raise CircleError("You can only delete your own entries.")
            del circle["transactions"][i]
            circle_activity(circle, by_member, "Entry deleted", tx_id)
            return t
    raise CircleError("That entry no longer exists.")


# ----------------------------------------------------------------------------
# CIRCLE: shared budget and allowance (organizer only)
# ----------------------------------------------------------------------------
def set_circle_budget(circle, by_member, amount, today=None):
    _require_organizer(circle, by_member)
    if not (0 <= amount <= MAX_AMOUNT):
        raise CircleError("Invalid budget.")
    set_monthly_budget(circle, amount, today)
    circle_activity(circle, by_member, "Budget updated")


def set_allowance(circle, by_member, member_id, amount):
    """Soft monthly spending limit for one member (0 = no limit)."""
    _require_organizer(circle, by_member)
    m = member_by_id(circle, member_id)
    if m is None:
        raise CircleError("That member does not exist.")
    if not (0 <= amount <= MAX_AMOUNT):
        raise CircleError("Invalid allowance.")
    m["allowance"] = round(amount, 2)
    circle_activity(circle, by_member, "Allowance updated")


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
    circle_activity(circle, by_member, "Bill added", bill["id"])
    return bill


def remove_bill(circle, by_member, bill_id):
    _require_organizer(circle, by_member)
    for i, b in enumerate(circle["bills"]):
        if b["id"] == bill_id:
            del circle["bills"][i]
            circle_activity(circle, by_member, "Bill removed", bill_id)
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
        created = date(today.year, today.month, 1)
    paid = bill.get("last_paid") or ""
    y, m = created.year, created.month
    if valid_month(paid) and paid >= month_key(y, m):
        y, m = next_month(int(paid[:4]), int(paid[5:]))
    while True:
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
            circle_activity(circle, member_id, "Bill marked paid", bill_id)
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
    limit = month_budget(circle, year, month)
    return {"circle": budget_level(stats["spent"], circle["budget"] if limit is None else limit),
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
    budget = month_budget(circle, year, month)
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
        money(budget) if budget else "unknown" if budget is None else "not set"))
    out.append("Total spent        : {}".format(money(stats["spent"])))
    if budget:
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


def circle_report_rows(circle, year, month):
    stats = circle_month_stats(circle, year, month)
    rows = sorted((t for t in circle["transactions"] if _in_month(t, year, month)),
                  key=lambda t: (t["date"], t["id"]))
    yield ("Circle", circle["name"], "Month", "{} {}".format(MONTHS[month - 1], year))
    yield ()
    yield ("Date", "Member", "Type", "Category", "Note", "Amount (Rs.)")
    for t in rows:
        yield (date.fromisoformat(t["date"]).strftime("%d-%m-%Y"),
               member_name(circle, t["member"]), t["kind"].title(), t["category"],
               t["note"], "{:.2f}".format(t["amount"]))
    yield ()
    yield ("Member", "Contributed (Rs.)", "Spent (Rs.)", "Allowance (Rs.)")
    for member in circle["members"]:
        member_stats = stats["by_member"][member["id"]]
        allowance = member["allowance"]
        yield (member["name"], "{:.2f}".format(member_stats["contributed"]),
               "{:.2f}".format(member_stats["spent"]), "{:.2f}".format(allowance) if allowance else "")
    budget = month_budget(circle, year, month)
    yield ()
    yield ("Shared budget (Rs.)", "{:.2f}".format(budget) if budget is not None else "")
    yield ("Total spent (Rs.)", "{:.2f}".format(stats["spent"]))
    yield ("Total contributed (Rs.)", "{:.2f}".format(stats["contributed"]))


def write_csv(circle, year, month, path):
    """Compatibility entry point for projects importing this public name."""
    from storage import write_circle_csv
    write_circle_csv(circle, year, month, path)


def write_export(circle, year, month, path):
    """Compatibility entry point for projects importing this public name."""
    from storage import export_circle
    export_circle(circle, year, month, path)

# V3 rules

def valid_month(key):
    return (isinstance(key, str) and re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", key)
            is not None and 1900 <= int(key[:4]) <= 2100)


def pin_record(pin):
    if not re.fullmatch(r"[0-9]{4,6}", pin):
        raise ValueError("Enter a PIN of 4 to 6 digits.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, PIN_ITERATIONS)
    return {"salt": salt.hex(), "hash": digest.hex(), "iterations": PIN_ITERATIONS,
            "attempts": 0, "until": 0}


def verify_pin(record, pin, now):
    """Update persistent attempt state and return (unlocked, seconds remaining)."""
    remaining = math.ceil(record["until"] - now)
    if remaining > 0:
        return False, remaining
    valid = False
    if re.fullmatch(r"[0-9]{4,6}", pin):
        digest = hashlib.pbkdf2_hmac("sha256", pin.encode(),
                                     bytes.fromhex(record["salt"]), record["iterations"])
        valid = hmac.compare_digest(digest, bytes.fromhex(record["hash"]))
    if valid:
        record.update(attempts=0, until=0)
        return True, 0
    record["attempts"] += 1
    if record["attempts"] == 5:
        record.update(attempts=0, until=now + 30)
        return False, 30
    return False, 0


def set_monthly_budget(data, amount, today=None):
    today = today or date.today()
    data["budget"] = round(amount, 2)
    data.setdefault("budget_history", {})[month_key(today.year, today.month)] = data["budget"]


def month_budget(data, year, month, today=None):
    today = today or date.today()
    key = month_key(year, month)
    history = data.get("budget_history", {})
    if key in history:
        return history[key]
    if key == month_key(today.year, today.month):
        return data["budget"]
    if key < month_key(today.year, today.month):
        prior = max((recorded for recorded in history if recorded <= key), default=None)
        if prior is not None:
            return history[prior]
    return None


def six_months(year, month):
    result = []
    for _ in range(6):
        result.append((year, month))
        year, month = prev_month(year, month)
    return list(reversed(result))


def personal_insights(transactions, year, month, today=None):
    today = today or date.today()
    income, spent, by_cat = personal_month_totals(transactions, year, month)
    if not any(_in_month(t, year, month) for t in transactions):
        return ["No transactions in this month."]
    result = []
    if income:
        result.append("Savings rate: {:.1%}".format((income - spent) / income))
    if by_cat:
        top = max(by_cat, key=by_cat.get)
        result.append("Top spending category: {}".format(top))
    prev_y, prev_m = prev_month(year, month)
    previous = personal_month_totals(transactions, prev_y, prev_m)[1]
    if previous and (year, month) < (today.year, today.month):
        result.append("Spending change vs previous month: {:+.1%}".format(spent / previous - 1))
    elif (year, month) == (today.year, today.month):
        result.append("Current month totals include activity recorded so far.")
    return result


def add_recurring(data, kind, amount, category, note, day, starts):
    _check_schedule(kind, amount, category, day)
    schedule = {"id": secrets.token_hex(8), "type": kind, "amount": round(amount, 2),
                "category": category, "note": clean_note(note), "due_day": day,
                "starts": starts.isoformat(), "through": ""}
    data.setdefault("recurring", []).append(schedule)
    return schedule


def _check_schedule(kind, amount, category, day):
    categories = EXPENSE_CATS if kind == "expense" else INCOME_CATS
    if kind not in ("expense", "income") or category not in categories:
        raise ValueError("Choose a valid type and category.")
    if not (to_paise(amount) > 0 and type(day) is int and 1 <= day <= 31):
        raise ValueError("Enter an amount and a due day from 1 to 31.")


def edit_recurring(data, schedule_id, kind, amount, category, note, day):
    _check_schedule(kind, amount, category, day)
    for schedule in data["recurring"]:
        if schedule["id"] == schedule_id:
            schedule.update(type=kind, amount=round(amount, 2), category=category,
                            note=clean_note(note), due_day=day)
            return schedule
    raise ValueError("That recurring schedule no longer exists.")


def generate_recurring(data, today):
    """Advance each schedule cursor even if the generated entry is later deleted."""
    created = 0
    for schedule in data.get("recurring", []):
        starts = date.fromisoformat(schedule["starts"])
        year, month = starts.year, starts.month
        through = schedule["through"]
        if through:
            year, month = next_month(int(through[:4]), int(through[5:]))
        while (year, month) <= (today.year, today.month):
            due = due_date_for(schedule, year, month)
            if due > today:
                break
            schedule["through"] = month_key(year, month)
            if due >= starts:
                entry = {k: schedule[k] for k in ("type", "amount", "category", "note")}
                entry.update(id=data["next_id"], date=due.isoformat(), shared=False)
                data["transactions"].append(entry)
                data["next_id"] += 1
                created += 1
            year, month = next_month(year, month)
    return created


def to_paise(amount):
    try:
        value = Decimal(str(amount))
        if not value.is_finite() or value < 0 or value > MAX_AMOUNT:
            raise ValueError("Enter a valid nonnegative amount.")
        minor = value * 100
        if minor != minor.to_integral_value():
            raise ValueError("Enter at most two decimal places.")
        return int(minor)
    except InvalidOperation:
        raise ValueError("Enter a valid amount.") from None


def split_shares(amount, mode, participants):
    """Return member -> integer paise, with deterministic rounding."""
    total = to_paise(amount)
    people = list(participants)
    if not total or len(people) < 2:
        raise ValueError("Choose at least two participants and a positive amount.")
    if mode == "equal":
        each, extra = divmod(total, len(people))
        return {person: each + (i < extra) for i, person in enumerate(people)}
    shares = {person: to_paise(participants[person]) for person in people}
    if mode == "exact":
        if sum(shares.values()) != total:
            raise ValueError("Exact shares must add up to the expense.")
        return shares
    if mode != "percentage" or sum(shares.values()) != 10_000:
        raise ValueError("Percentages must add up to 100.")
    rounded = {person: total * shares[person] // 10_000 for person in people}
    order = sorted(people, key=lambda person: -(total * shares[person] % 10_000))
    for person in order[:total - sum(rounded.values())]:
        rounded[person] += 1
    return rounded


def validate_split(circle, amount, payer, mode, participants):
    _require_member(circle, payer)
    if mode is None:
        return None
    for person in participants:
        _require_member(circle, person)
    return split_shares(amount, mode, participants)


def add_split_expense(circle, payer, amount, category, note, day, mode=None,
                      participants=None):
    shares = validate_split(circle, amount, payer, mode, participants)
    entry = add_circle_txn(circle, "expense", payer, amount, category, note, day)
    if shares is not None:
        entry["split"] = shares
    return entry


def edit_circle_txn(circle, tx_id, actor, amount, category, note, day,
                    mode=None, participants=None):
    _require_member(circle, actor)
    target = next((t for t in circle["transactions"] if t["id"] == tx_id), None)
    if target is None or target["kind"] != "expense":
        raise CircleError("That expense no longer exists.")
    if target["member"] != actor and not is_organizer(circle, actor):
        raise CircleError("You can only edit your own expenses.")
    if not 0 < to_paise(amount) or not valid_category(category):
        raise ValueError("Enter an amount and choose an expense category.")
    shares = validate_split(circle, amount, target["member"], mode, participants)
    if mode is None and participants is None:
        shares = target.get("split")
        if shares and sum(shares.values()) != to_paise(amount):
            raise ValueError("Update the split to match the new amount.")
    target.update(amount=amount, category=category, note=clean_note(note), date=day.isoformat())
    target.pop("split", None)
    if shares is not None:
        target["split"] = shares
    circle_activity(circle, actor, "Expense edited", tx_id)
    return target


def restore_circle_txn(circle, entry, actor):
    _require_member(circle, actor)
    if entry["member"] != actor and not is_organizer(circle, actor):
        raise CircleError("You can only restore your own entries.")
    restore_entry(circle, entry)
    circle_activity(circle, actor, "Entry restored", entry["id"])


def restore_entry(data, entry):
    if any(t["id"] == entry["id"] for t in data["transactions"]):
        raise ValueError("That entry already exists.")
    data["transactions"].append(dict(entry))
    data["next_id"] = max(data["next_id"], entry["id"] + 1)


def circle_activity(circle, actor, action, ref=None):
    activity = circle.setdefault("activity", [])
    activity.append({"actor": actor, "action": action, "ref": ref,
                     "at": datetime.now().isoformat(timespec="seconds")})
    del activity[:-500]


def settlement_balances(circle):
    balances = {member["id"]: 0 for member in circle["members"]}
    for t in circle["transactions"]:
        if t.get("split"):
            for person, share in t["split"].items():
                balances[person] -= share
                balances[t["member"]] += share
    for item in circle.get("settlements", []):
        balances[item["payer"]] += item["paise"]
        balances[item["recipient"]] -= item["paise"]
    return balances


def suggested_settlements(circle):
    balances = settlement_balances(circle)
    debts = [[person, -value] for person, value in sorted(balances.items()) if value < 0]
    credits = [[person, value] for person, value in sorted(balances.items()) if value > 0]
    result = []
    i = j = 0
    while i < len(debts) and j < len(credits):
        amount = min(debts[i][1], credits[j][1])
        result.append((debts[i][0], credits[j][0], amount))
        debts[i][1] -= amount
        credits[j][1] -= amount
        i += debts[i][1] == 0
        j += credits[j][1] == 0
    return result


def record_settlement(circle, actor, payer, recipient, paise, day):
    _require_member(circle, actor)
    _require_member(circle, payer)
    _require_member(circle, recipient)
    if actor != payer and not is_organizer(circle, actor):
        raise CircleError("Only the payer or organizer can record this settlement.")
    balances = settlement_balances(circle)
    if type(paise) is not int or payer == recipient or not (
            0 < paise <= min(-balances[payer], balances[recipient])):
        raise CircleError("The outstanding balances changed. Refresh and try again.")
    circle.setdefault("settlements", []).append(
        {"payer": payer, "recipient": recipient, "paise": paise, "date": day.isoformat()})
    circle_activity(circle, actor, "Settlement recorded")


def edit_bill(circle, actor, bill_id, name, amount, due_day, category):
    _require_organizer(circle, actor)
    bill = next((b for b in circle["bills"] if b["id"] == bill_id), None)
    if bill is None:
        raise CircleError("That bill no longer exists.")
    if not (0 < to_paise(amount) and 1 <= due_day <= 31 and category in EXPENSE_CATS):
        raise ValueError("Enter an amount, a category and a due day from 1 to 31.")
    bill.update(name=clean_name(name, "Name", 30), amount=amount, due_day=due_day,
                category=category)
    circle_activity(circle, actor, "Bill edited", bill_id)
    return bill


def set_category_budget(data, category, amount):
    if category not in EXPENSE_CATS or not 0 <= amount <= MAX_AMOUNT:
        raise ValueError("Choose a category and enter a valid amount.")
    limits = data.setdefault("category_budgets", {})
    if amount:
        limits[category] = round(amount, 2)
    else:
        limits.pop(category, None)


def add_goal(data, name, target):
    if not 0 < to_paise(target):
        raise ValueError("Enter a positive goal target.")
    goal = {"id": secrets.token_hex(8), "name": clean_name(name, "Goal", 30),
            "target": target, "saved": 0.0}
    data.setdefault("goals", []).append(goal)
    return goal


def allocate_goal(data, goal_id, amount):
    goals = data.get("goals", [])
    goal = next((g for g in goals if g["id"] == goal_id), None)
    if goal is None:
        raise ValueError("That goal no longer exists.")
    balance = sum(to_paise(t["amount"]) * (1 if t["type"] == "income" else -1)
                  for t in data["transactions"])
    available = balance - sum(to_paise(g["saved"]) for g in goals)
    delta = to_paise(abs(amount)) * (-1 if amount < 0 else 1)
    saved = to_paise(goal["saved"]) + delta
    if (delta > 0 and delta > available) or not 0 <= saved <= to_paise(goal["target"]):
        raise ValueError("Check your available balance and the goal target.")
    goal["saved"] = saved / 100


def personal_history(transactions, month="", category="", kind="", query="", sort="Newest"):
    query = query.casefold().strip()
    rows = [t for t in transactions if (not month or t["date"][:7] == month)
            and (not category or t["category"] == category)
            and (not kind or t["type"] == kind)
            and (not query or query in " ".join((t["note"], t["category"], t["date"],
                                                str(t["amount"]), t["type"])).casefold())]
    sort_key = (lambda t: (t["amount"], t["date"], t["id"])) if sort == "Highest amount" else (
        lambda t: (t["date"], t["id"]))
    return sorted(rows, key=sort_key, reverse=sort != "Oldest")


def category_budget_level(data, category, day):
    limit = data["category_budgets"].get(category, 0)
    if not limit:
        return 0
    _, _, totals = personal_month_totals(data["transactions"], day.year, day.month)
    return budget_level(totals.get(category, 0), limit)

