"""
storage.py - everything that touches files. Data is stored as JSON.

PRIVACY BY DESIGN - personal data and Circle data live in SEPARATE files:

    data/settings.json          who uses this app + theme
    data/personal_<id>.json     ONE PERSON'S private space (income, personal
                                budget, personal expenses). The Circle code
                                never opens this file.
    data/circle_<name>.json     the shared Circle: members, shared budget,
                                shared expenses, allowances, bills.
                                It never contains anyone's personal income.

To share a Circle between laptops, copy/share the circle_<name>.json file
(for example through a shared folder). Every change re-reads the file first
(see update_circle), so two people adding entries do not overwrite each other.

SCHEMAS
-------
personal_<id>.json
  { "version": 1,
    "profile": {"id": "son", "name": "Son"},
    "budget": 8000.0,
    "circle_file": null | "/path/circle_sharma-family.json",
    "transactions": [ {"id": 1, "type": "expense" | "income",
                       "amount": 250.0, "category": "Food", "note": "Lunch",
                       "date": "2026-11-14", "shared": false} ],
    "next_id": 2 }

circle_<name>.json
  { "version": 1, "name": "Sharma Family", "organizer": "dad",
    "budget": 30000.0,
    "members": [ {"id": "dad", "name": "Dad", "allowance": 0.0} ],
    "transactions": [ {"id": 1, "kind": "expense" | "contribution",
                       "member": "dad", "amount": 1200.0,
                       "category": "Groceries", "note": "", "date": "2026-11-14"} ],
    "bills": [ {"id": 1, "name": "Wi-Fi", "amount": 999.0, "due_day": 5,
                "category": "Bills", "last_paid": "2026-10",
                "created": "2026-09-01"} ],
    "next_id": 2, "next_bill_id": 2 }
"""

import glob
import json
import math
import os
from datetime import date

import logic


class StorageError(Exception):
    """A file could not be read or written. Message is user-friendly."""


# ----------------------------------------------------------------------------
# Paths and low-level reading / writing
# ----------------------------------------------------------------------------
def data_dir():
    return (os.environ.get("SPENDSENSE_DATA")
            or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))


def settings_path():
    return os.path.join(data_dir(), "settings.json")


def personal_path(profile_id):
    return os.path.join(data_dir(), "personal_{}.json".format(profile_id))


def atomic_write(path, obj):
    """Write to a temp file first, then replace: no half-written files."""
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as e:
        raise StorageError("Could not save the file:\n{}".format(e)) from None


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except OSError:
        raise StorageError("Could not open the file:\n{}".format(path)) from None
    except ValueError:
        raise StorageError("The file is damaged:\n{}".format(path)) from None


def _backup_corrupt(path):
    try:
        os.replace(path, path + ".corrupt")
    except OSError:
        pass


def _is_amount(x, allow_zero=False):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return False
    return (math.isfinite(v) and v <= logic.MAX_AMOUNT
            and (v >= 0 if allow_zero else v > 0))


def _is_date(s):
    try:
        d = date.fromisoformat(s)
    except (TypeError, ValueError):
        return False
    return 1900 <= d.year <= 2100


# ----------------------------------------------------------------------------
# Settings (people who use this computer + theme)
# ----------------------------------------------------------------------------
def default_settings():
    return {"profiles": [], "last": None, "theme": "light"}


def load_settings():
    path = settings_path()
    if not os.path.exists(path):
        return default_settings()
    try:
        raw = read_json(path)
        s = default_settings()
        for p in raw.get("profiles", []):
            if (isinstance(p.get("id"), str) and isinstance(p.get("name"), str)
                    and p["id"] and p["name"]):
                s["profiles"].append({"id": p["id"], "name": p["name"]})
        if raw.get("theme") in ("light", "dark"):
            s["theme"] = raw["theme"]
        ids = {p["id"] for p in s["profiles"]}
        s["last"] = raw.get("last") if raw.get("last") in ids else None
        return s
    except (StorageError, AttributeError, TypeError):
        _backup_corrupt(path)
        return default_settings()


def save_settings(settings):
    atomic_write(settings_path(), settings)


def add_profile(settings, name):
    """Creates a new person on this computer. Raises ValueError if invalid."""
    name = logic.clean_name(name, "Name")
    if any(p["name"].lower() == name.lower() for p in settings["profiles"]):
        raise ValueError("Someone with this name already exists.")
    base = logic.slugify(name)
    ids = {p["id"] for p in settings["profiles"]}
    pid, n = base, 2
    while pid in ids:
        pid = "{}-{}".format(base, n)
        n += 1
    profile = {"id": pid, "name": name}
    settings["profiles"].append(profile)
    return profile


# ----------------------------------------------------------------------------
# Personal files
# ----------------------------------------------------------------------------
def new_personal(profile):
    return {"version": 1, "profile": dict(profile), "budget": 0.0,
            "circle_file": None, "transactions": [], "next_id": 1}


def _valid_personal_tx(t):
    try:
        return (t["type"] in ("income", "expense") and _is_amount(t["amount"])
                and _is_date(t["date"]) and isinstance(t["category"], str)
                and isinstance(t["note"], str) and isinstance(t["id"], int))
    except (KeyError, TypeError):
        return False


def load_personal(profile):
    """Returns (data, warning). A damaged file is kept as .corrupt."""
    path = personal_path(profile["id"])
    data = new_personal(profile)
    if not os.path.exists(path):
        return data, None
    try:
        raw = read_json(path)
        if _is_amount(raw.get("budget", 0), allow_zero=True):
            data["budget"] = float(raw.get("budget", 0))
        cf = raw.get("circle_file")
        data["circle_file"] = cf if isinstance(cf, str) and cf else None
        skipped = 0
        seen = set()
        for t in raw.get("transactions", []):
            if _valid_personal_tx(t) and t["id"] not in seen:
                seen.add(t["id"])
                data["transactions"].append({
                    "id": t["id"], "type": t["type"],
                    "amount": round(float(t["amount"]), 2),
                    "category": t["category"], "note": t["note"],
                    "date": t["date"], "shared": bool(t.get("shared", False))})
            else:
                skipped += 1
        data["next_id"] = max([t["id"] for t in data["transactions"]] + [0]) + 1
        warn = None
        if skipped:
            warn = "{} damaged record(s) were skipped.".format(skipped)
        return data, warn
    except (StorageError, AttributeError, TypeError):
        _backup_corrupt(path)
        return (new_personal(profile),
                "Your personal file was unreadable. It was kept as "
                "'{}.corrupt' and a fresh start was made.".format(
                    os.path.basename(path)))


def save_personal(data):
    atomic_write(personal_path(data["profile"]["id"]), data)


# ----------------------------------------------------------------------------
# Circle files
# ----------------------------------------------------------------------------
def _sanitize_circle(raw):
    if not isinstance(raw, dict):
        raise StorageError("This file is not a SpendSense Circle.")
    name = raw.get("name")
    organizer = raw.get("organizer")
    if not (isinstance(name, str) and name and isinstance(organizer, str)
            and isinstance(raw.get("members"), list)):
        raise StorageError("This file is not a SpendSense Circle.")
    circle = logic.new_circle(name, organizer, "", 0.0)
    circle["members"] = []
    if _is_amount(raw.get("budget", 0), allow_zero=True):
        circle["budget"] = float(raw.get("budget", 0))
    for m in raw["members"]:
        try:
            if (isinstance(m["id"], str) and isinstance(m["name"], str)
                    and m["id"] and m["name"]
                    and logic.member_by_id(circle, m["id"]) is None):
                allowance = float(m.get("allowance", 0))
                if not _is_amount(allowance, allow_zero=True):
                    allowance = 0.0
                circle["members"].append({"id": m["id"], "name": m["name"],
                                          "allowance": allowance})
        except (KeyError, TypeError):
            continue
    if logic.member_by_id(circle, organizer) is None:
        raise StorageError("This Circle file has no organizer.")
    seen = set()
    for t in raw.get("transactions", []):
        try:
            if (t["kind"] in ("expense", "contribution")
                    and isinstance(t["member"], str)
                    and _is_amount(t["amount"]) and _is_date(t["date"])
                    and isinstance(t["category"], str)
                    and isinstance(t["note"], str)
                    and isinstance(t["id"], int) and t["id"] not in seen):
                seen.add(t["id"])
                circle["transactions"].append({
                    "id": t["id"], "kind": t["kind"], "member": t["member"],
                    "amount": round(float(t["amount"]), 2),
                    "category": t["category"], "note": t["note"],
                    "date": t["date"]})
        except (KeyError, TypeError):
            continue
    seen = set()
    for b in raw.get("bills", []):
        try:
            if (isinstance(b["id"], int) and b["id"] not in seen
                    and isinstance(b["name"], str) and b["name"]
                    and _is_amount(b["amount"])
                    and isinstance(b["due_day"], int)
                    and 1 <= b["due_day"] <= 31
                    and isinstance(b["category"], str)):
                seen.add(b["id"])
                circle["bills"].append({
                    "id": b["id"], "name": b["name"],
                    "amount": round(float(b["amount"]), 2),
                    "due_day": b["due_day"], "category": b["category"],
                    "last_paid": b["last_paid"] if isinstance(
                        b.get("last_paid"), str) else "",
                    "created": b["created"] if isinstance(
                        b.get("created"), str) else ""})
        except (KeyError, TypeError):
            continue
    circle["next_id"] = max([t["id"] for t in circle["transactions"]] + [0]) + 1
    circle["next_bill_id"] = max([b["id"] for b in circle["bills"]] + [0]) + 1
    return circle


def load_circle(path):
    return _sanitize_circle(read_json(path))


def save_circle(path, circle):
    atomic_write(path, circle)


def update_circle(path, change):
    """
    Safe read-modify-write: load the LATEST file, apply change(circle), save.
    Returns whatever change() returns. If change() raises, nothing is saved.
    """
    circle = load_circle(path)
    result = change(circle)
    save_circle(path, circle)
    return result


def create_circle_file(circle):
    base = "circle_{}".format(logic.slugify(circle["name"]))
    path = os.path.join(data_dir(), base + ".json")
    n = 2
    while os.path.exists(path):
        path = os.path.join(data_dir(), "{}-{}.json".format(base, n))
        n += 1
    save_circle(path, circle)
    return path


def find_circles():
    """Circle files found in the data folder: [(path, circle_name), ...]."""
    found = []
    for path in sorted(glob.glob(os.path.join(data_dir(), "circle_*.json"))):
        try:
            found.append((path, load_circle(path)["name"]))
        except StorageError:
            continue
    return found
