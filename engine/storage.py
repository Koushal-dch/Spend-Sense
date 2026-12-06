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
import csv
import json
import math
import os
import re
import shutil
import tempfile
import time
import zipfile
from contextlib import ExitStack, contextmanager
from copy import deepcopy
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
    if not isinstance(profile_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", profile_id):
        raise StorageError("Invalid profile identifier.")
    return os.path.join(data_dir(), "personal_{}.json".format(profile_id))


def atomic_write(path, obj):
    """Write to a temp file first, then replace: no half-written files."""
    tmp = None
    try:
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                         delete=False, suffix=".tmp") as f:
            tmp = f.name
            json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        _replace(tmp, path)
    except (OSError, ValueError, TypeError):
        raise StorageError("Could not save the file.") from None
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _replace(src, dst):
    for attempt in range(8):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.025)


@contextmanager
def _lock(path):
    """OS-held lock released on process exit. The empty sidecar stays in place."""
    path = os.path.realpath(path)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lock = open(path + ".lock", "a+b")
    except OSError:
        raise StorageError("Could not open the file lock.") from None
    with lock:
        if os.name == "nt":
            import msvcrt

            def acquire():
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        deadline = time.monotonic() + 2.0
        while True:
            try:
                acquire()
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise StorageError("The file is busy. Try again in a moment.") from None
                time.sleep(0.035)
        yield


def _local_lock():
    return _lock(os.path.join(data_dir(), ".spendsense"))


def _save_version(path, data):
    """Keep recent validated versions available for recovery."""
    if os.path.isfile(path):
        _save_recovery(path)
    atomic_write(path, data)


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
        dest = path + ".corrupt"
        if os.path.exists(dest):
            dest += "." + str(time.time_ns())
        os.replace(path, dest)
    except OSError:
        pass


def _is_amount(x, allow_zero=False):
    if isinstance(x, bool):
        return False
    try:
        v = float(x)
    except (TypeError, ValueError, OverflowError):
        return False
    return (math.isfinite(v) and v <= logic.MAX_AMOUNT
            and (v >= 0 if allow_zero else round(v, 2) > 0))


def _is_date(s):
    try:
        d = date.fromisoformat(s)
    except (TypeError, ValueError):
        return False
    return 1900 <= d.year <= 2100 and d.isoformat() == s


# ----------------------------------------------------------------------------
# Settings (people who use this computer + theme)
# ----------------------------------------------------------------------------
def default_settings():
    return {"version": logic.SCHEMA_VERSION, "profiles": [], "last": None,
            "theme": "light", "show_intro": True, "reduce_motion": False}


def load_settings():
    path = settings_path()
    if not os.path.exists(path):
        return default_settings()
    try:
        return _sanitize_settings(read_json(path))
    except FutureVersionError:
        raise
    except (StorageError, AttributeError, TypeError):
        _backup_corrupt(path)
        return default_settings()


def save_settings(settings):
    with _local_lock():
        _save_version(settings_path(), _sanitize_settings(settings))


def update_settings(change):
    with _local_lock():
        settings = load_settings()
        before = deepcopy(settings)
        result = change(settings)
        if settings != before or not os.path.exists(settings_path()):
            _save_version(settings_path(), settings)
    return settings, result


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
    return {"version": logic.SCHEMA_VERSION,
            "profile": {"id": profile["id"], "name": profile["name"]}, "budget": 0.0,
            "circle_file": None, "transactions": [], "next_id": 1, "pin": None,
            "budget_history": {}, "category_budgets": {}, "goals": [], "recurring": []}


def _valid_personal_tx(t):
    try:
        return (t["type"] in ("income", "expense") and _is_amount(t["amount"])
                and _is_date(t["date"]) and isinstance(t["category"], str)
                and isinstance(t["note"], str) and type(t["id"]) is int and t["id"] > 0)
    except (KeyError, TypeError):
        return False


def load_personal(profile):
    """Returns (data, warning). A damaged file is kept as .corrupt."""
    path = personal_path(profile["id"])
    if not os.path.exists(path):
        return new_personal(profile), None
    try:
        return _sanitize_personal(read_json(path), profile)
    except (FutureVersionError, InvalidPinError):
        raise
    except (StorageError, AttributeError, TypeError, ValueError):
        _backup_corrupt(path)
        return (new_personal(profile),
                "Your personal file was unreadable. A copy was kept for recovery.")


def _sanitize_personal(raw, profile):
    _version(raw)
    data = new_personal(profile)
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
    data["next_id"] = _next_id(raw.get("next_id"), data["transactions"])
    data["budget_history"] = _budgets(raw, "budget_history", logic.valid_month)
    data["category_budgets"] = _budgets(raw, "category_budgets",
                                        logic.EXPENSE_CATS.__contains__)
    data["pin"] = _sanitize_pin(raw.get("pin"))
    data["goals"] = _goals(raw.get("goals", []))
    data["recurring"] = _recurring(raw.get("recurring", []))
    warn = None
    if skipped:
        warn = "{} damaged record(s) were skipped.".format(skipped)
    return data, warn


def save_personal(data):
    with _local_lock():
        _save_version(personal_path(data["profile"]["id"]), data)


def update_personal(profile, change):
    with _local_lock():
        data, warning = load_personal(profile)
        before = deepcopy(data)
        result = change(data)
        path = personal_path(profile["id"])
        if data != before or not os.path.exists(path):
            _save_version(path, data)
    return data, result, warning


# ----------------------------------------------------------------------------
# Circle files
# ----------------------------------------------------------------------------
def _sanitize_circle(raw):
    _version(raw)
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
                allowance = m.get("allowance", 0)
                allowance = float(allowance) if _is_amount(allowance, allow_zero=True) else 0.0
                circle["members"].append({"id": m["id"], "name": m["name"],
                                          "allowance": allowance})
        except (KeyError, TypeError, ValueError, OverflowError):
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
                    and type(t["id"]) is int and t["id"] > 0 and t["id"] not in seen):
                seen.add(t["id"])
                entry = {
                    "id": t["id"], "kind": t["kind"], "member": t["member"],
                    "amount": round(float(t["amount"]), 2),
                    "category": t["category"], "note": t["note"],
                    "date": t["date"]}
                shares = t.get("split")
                member_ids = {m["id"] for m in circle["members"]}
                if (t["kind"] == "expense" and t["member"] in member_ids
                        and isinstance(shares, dict) and len(shares) >= 2
                        and shares.keys() <= member_ids
                        and all(type(v) is int and v >= 0 for v in shares.values())
                        and sum(shares.values()) == logic.to_paise(entry["amount"])):
                    entry["split"] = shares
                circle["transactions"].append(entry)
        except (KeyError, TypeError):
            continue
    seen = set()
    for b in raw.get("bills", []):
        try:
            if (type(b["id"]) is int and b["id"] > 0 and b["id"] not in seen
                    and isinstance(b["name"], str) and b["name"]
                    and _is_amount(b["amount"])
                    and type(b["due_day"]) is int
                    and 1 <= b["due_day"] <= 31
                    and isinstance(b["category"], str)):
                seen.add(b["id"])
                circle["bills"].append({
                    "id": b["id"], "name": b["name"],
                    "amount": round(float(b["amount"]), 2),
                    "due_day": b["due_day"], "category": b["category"],
                    "last_paid": b["last_paid"] if logic.valid_month(b.get("last_paid")) else "",
                    "created": b["created"] if _is_date(b.get("created")) else ""})
        except (KeyError, TypeError):
            continue
    circle["next_id"] = _next_id(raw.get("next_id"), circle["transactions"])
    circle["next_bill_id"] = _next_id(raw.get("next_bill_id"), circle["bills"])
    circle["budget_history"] = _budgets(raw, "budget_history", logic.valid_month)
    circle["settlements"] = _settlements(raw.get("settlements", []), circle)
    circle["activity"] = _activity(raw.get("activity", []), circle)
    return circle


def load_circle(path):
    try:
        return _sanitize_circle(read_json(path))
    except (AttributeError, TypeError, ValueError, OverflowError):
        raise StorageError("The Circle file is damaged.") from None


def save_circle(path, circle):
    with _lock(path):
        _save_version(path, _sanitize_circle(circle))


def update_circle(path, change):
    """
    Safe read-modify-write: load the LATEST file, apply change(circle), save.
    Returns whatever change() returns. If change() raises, nothing is saved.
    """
    with _lock(path):
        circle = load_circle(path)
        result = change(circle)
        _save_version(path, _sanitize_circle(circle))
    return result


def create_circle_file(circle):
    with _local_lock():
        return _create_circle_file(circle)


def _create_circle_file(circle):
    base = "circle_{}".format(logic.slugify(circle["name"]))
    path = os.path.join(data_dir(), base + ".json")
    n = 2
    while os.path.exists(path):
        path = os.path.join(data_dir(), "{}-{}.json".format(base, n))
        n += 1
    circle = deepcopy(circle)
    logic.set_monthly_budget(circle, circle["budget"])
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

class FutureVersionError(StorageError):
    """A newer app owns the file."""


class InvalidPinError(StorageError):
    """A protected profile cannot be safely unlocked."""


def _version(raw):
    if not isinstance(raw, dict):
        raise StorageError("Expected a SpendSense JSON object.")
    version = raw.get("version", 1)
    if type(version) is not int or version < 1:
        raise StorageError("Invalid data version.")
    if version > logic.SCHEMA_VERSION:
        raise FutureVersionError("This file was created by a newer version of SpendSense.")


def _sanitize_settings(raw):
    _version(raw)
    settings = default_settings()
    ids = set()
    for profile in raw.get("profiles", []):
        if not isinstance(profile, dict):
            continue
        pid, name = profile.get("id"), profile.get("name")
        if (isinstance(pid, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]*", pid)
                and pid not in ids and isinstance(name, str) and name.strip()):
            settings["profiles"].append({"id": pid, "name": name})
            ids.add(pid)
    if raw.get("theme") in ("light", "dark"):
        settings["theme"] = raw["theme"]
    if isinstance(raw.get("last"), str) and raw["last"] in ids:
        settings["last"] = raw["last"]
    for key in ("show_intro", "reduce_motion"):
        if isinstance(raw.get(key), bool):
            settings[key] = raw[key]
    return settings


def _sanitize_pin(pin):
    if pin is None:
        return None
    try:
        if (not re.fullmatch(r"[0-9a-f]{32}", pin["salt"])
                or not re.fullmatch(r"[0-9a-f]{64}", pin["hash"])
                or type(pin["iterations"]) is not int
                or not 100_000 <= pin["iterations"] <= 2_000_000
                or type(pin["attempts"]) is not int or not 0 <= pin["attempts"] < 5
                or not math.isfinite(pin["until"]) or pin["until"] < 0):
            raise ValueError
        return {k: pin[k] for k in ("salt", "hash", "iterations", "attempts", "until")}
    except (KeyError, TypeError, ValueError, OverflowError):
        raise InvalidPinError("The profile PIN record is damaged. Restore a valid backup.") from None


def _next_id(stored, rows):
    valid = stored if type(stored) is int and stored > 0 else 1
    return max([valid] + [row["id"] + 1 for row in rows])


def _budgets(raw, field, valid_key):
    entries = raw.get(field)
    if not isinstance(entries, dict):
        return {}
    return {k: round(float(v), 2) for k, v in entries.items()
            if valid_key(k) and _is_amount(v, True)}


def _objects(value):
    return (row for row in value if isinstance(row, dict)) if isinstance(value, list) else ()


def _goals(value):
    result = {}
    for row in _objects(value):
        key = row.get("id")
        if (isinstance(key, str) and key and isinstance(row.get("name"), str)
                and _is_amount(row.get("target")) and _is_amount(row.get("saved"), True)
                and float(row["saved"]) <= float(row["target"])):
            result[key] = {"id": key, "name": row["name"],
                           "target": round(float(row["target"]), 2),
                           "saved": round(float(row["saved"]), 2)}
    return list(result.values())


def _recurring(value):
    result = {}
    for row in _objects(value):
        key, kind = row.get("id"), row.get("type")
        cats = logic.EXPENSE_CATS if kind == "expense" else logic.INCOME_CATS
        if (isinstance(key, str) and key and kind in ("expense", "income")
                and _is_amount(row.get("amount")) and row.get("category") in cats
                and isinstance(row.get("note"), str) and _is_date(row.get("starts"))
                and type(row.get("due_day")) is int and 1 <= row["due_day"] <= 31
                and (row.get("through") == "" or logic.valid_month(row.get("through")))):
            result[key] = {k: row[k] for k in
                           ("id", "type", "category", "note", "starts", "due_day", "through")}
            result[key]["amount"] = round(float(row["amount"]), 2)
    return list(result.values())


def _settlements(value, circle):
    ids = [m["id"] for m in circle["members"]]
    return [{k: row[k] for k in ("payer", "recipient", "paise", "date")}
            for row in _objects(value)
            if row.get("payer") in ids and row.get("recipient") in ids
            and row["payer"] != row["recipient"] and _is_date(row.get("date"))
            and type(row.get("paise")) is int and 0 < row["paise"] <= logic.MAX_AMOUNT * 100]


_ACTIVITY_ACTIONS = (
    "Member joined", "Expense added", "Contribution added", "Entry deleted",
    "Budget updated", "Allowance updated", "Bill added", "Bill removed",
    "Bill marked paid", "Expense edited", "Entry restored", "Settlement recorded",
    "Bill edited",
)


def _activity(value, circle):
    ids = [m["id"] for m in circle["members"]]
    return [{k: row.get(k) for k in ("actor", "action", "ref", "at")}
            for row in _objects(value)
            if row.get("actor") in ids and row.get("action") in _ACTIVITY_ACTIONS
            and (row.get("ref") is None or type(row["ref"]) is int)
            and isinstance(row.get("at"), str)
            and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}", row["at"])][-500:]


_BACKUP_NAME = re.compile(r"(?:settings|(?:personal|circle)_[a-z0-9][a-z0-9-]*)\.json")
_BACKUP_LIMIT = 64 * 1024 * 1024


def _data_files():
    return sorted(p for p in glob.glob(os.path.join(data_dir(), "*.json"))
                  if _BACKUP_NAME.fullmatch(os.path.basename(p)) and not os.path.islink(p))


def backup_profiles():
    """Include protected profile files even if they are absent from the picker."""
    profiles = {p["id"]: p for p in load_settings()["profiles"]}
    for path in _data_files():
        name = os.path.basename(path)
        if name.startswith("personal_") and name[9:-5] not in profiles:
            raw = read_json(path)
            profile = raw.get("profile") if isinstance(raw, dict) else None
            if (isinstance(profile, dict) and profile.get("id") == name[9:-5]
                    and isinstance(profile.get("name"), str)):
                profiles[profile["id"]] = profile
    return list(profiles.values())


def _backup_payload(name, raw):
    if name == "settings.json":
        clean = _sanitize_settings(raw)
        if len(clean["profiles"]) != len(raw.get("profiles", [])):
            raise StorageError("The ZIP contains invalid profile settings.")
        return clean
    if name.startswith("personal_"):
        _version(raw)
        profile = raw.get("profile")
        if (not isinstance(profile, dict)
                or profile.get("id") != name[9:-5] or not isinstance(profile.get("name"), str)
                or not profile["name"].strip()):
            raise StorageError("A profile file in the ZIP does not match its filename.")
        clean, warning = _sanitize_personal(raw, profile)
        if warning or any(len(clean[k]) != len(raw.get(k, [])) for k in ("goals", "recurring")):
            raise StorageError("A personal file in the ZIP contains invalid records.")
        return clean
    clean = _sanitize_circle(raw)
    if any(len(clean[k]) != len(raw.get(k, [])) for k in
           ("members", "transactions", "bills", "settlements", "activity")):
        raise StorageError("A Circle file in the ZIP contains invalid records.")
    if any("split" in old and "split" not in new for old, new in
           zip(raw.get("transactions", []), clean["transactions"])):
        raise StorageError("A Circle file in the ZIP contains an invalid split.")
    return clean


def _locked_circles(stack, paths):
    for path in sorted({os.path.realpath(p) for p in paths if os.path.basename(p).startswith("circle_")}):
        stack.enter_context(_lock(path))


def export_backup(destination):
    """Export recognized local files, including private data and PIN hashes."""
    tmp = None
    try:
        with _local_lock(), ExitStack() as stack:
            files = _data_files()
            if not files:
                raise StorageError("There is no local data to back up.")
            if os.path.realpath(destination) in {os.path.realpath(p) for p in files}:
                raise StorageError("Choose a destination outside your data files.")
            _locked_circles(stack, files)
            with tempfile.NamedTemporaryFile(dir=os.path.dirname(os.path.abspath(destination)),
                                             delete=False, suffix=".tmp") as f:
                tmp = f.name
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as archive:
                for path in files:
                    name = os.path.basename(path)
                    payload = _backup_payload(name, read_json(path))
                    archive.writestr(name, json.dumps(payload, ensure_ascii=False, allow_nan=False))
            inspect_backup(tmp)
            _replace(tmp, destination)
    except (OSError, ValueError, TypeError):
        raise StorageError("Could not write the backup ZIP.") from None
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def inspect_backup(source):
    """Return fully validated, sanitized snapshots without extracting ZIP paths."""
    try:
        with zipfile.ZipFile(source, "r") as archive:
            entries = archive.infolist()
            if (not entries or len(entries) > 1000
                    or sum(e.file_size for e in entries) > _BACKUP_LIMIT):
                raise StorageError("The backup ZIP is empty or too large.")
            payloads = {}
            for entry in entries:
                name = entry.filename
                if not _BACKUP_NAME.fullmatch(name) or name in payloads or entry.is_dir():
                    raise StorageError("The backup ZIP contains an unexpected or duplicate path.")
                payloads[name] = _backup_payload(name, json.loads(archive.read(entry)))
            return payloads
    except (OSError, ValueError, TypeError, KeyError, AttributeError, zipfile.BadZipFile,
            RuntimeError, NotImplementedError, OverflowError):
        raise StorageError("Could not validate the backup ZIP.") from None


def restore_backup(payloads):
    """Apply a confirmed snapshot. Keep originals if any replace fails."""
    clean = {}
    for name, raw in payloads.items():
        if not _BACKUP_NAME.fullmatch(name):
            raise StorageError("Invalid backup filename.")
        clean[name] = _backup_payload(name, raw)
    with _local_lock(), ExitStack() as stack:
        paths = {name: os.path.join(data_dir(), name) for name in clean}
        _locked_circles(stack, paths.values())
        with tempfile.TemporaryDirectory(dir=data_dir(), prefix=".restore-") as staging:
            original = {}
            for name, path in paths.items():
                atomic_write(os.path.join(staging, "new-" + name), clean[name])
                if os.path.exists(path):
                    original[name] = os.path.join(staging, "old-" + name)
                    shutil.copyfile(path, original[name])
                    _save_recovery(path)
            replaced = []
            try:
                for name, path in paths.items():
                    _replace(os.path.join(staging, "new-" + name), path)
                    replaced.append(name)
            except OSError:
                rollback_failed = False
                for name in reversed(replaced):
                    try:
                        if name in original:
                            _replace(original[name], paths[name])
                        else:
                            os.remove(paths[name])
                    except OSError:
                        rollback_failed = True
                if rollback_failed:
                    raise StorageError("Restore was interrupted. Use the .previous recovery files.") from None
                raise StorageError("Restore failed. Your prior files were put back.") from None


def _save_recovery(path):
    path = os.fspath(path)
    name = os.path.basename(path)

    def valid_snapshot(source):
        try:
            raw = read_json(source)
            _backup_payload(name, raw)
            return raw
        except (StorageError, AttributeError, TypeError, ValueError, KeyError):
            return None

    current = valid_snapshot(path)
    if current is None:
        return
    prior = valid_snapshot(path + ".previous")
    if current == prior:
        return
    if prior is not None:
        atomic_write(path + ".previous.2", prior)
    atomic_write(path + ".previous", current)


def log_failure():
    """Record a generic event without exception text, paths, or identifiers."""
    try:
        os.makedirs(data_dir(), exist_ok=True)
        path = os.path.join(data_dir(), "spendsense.log")
        mode = "w" if os.path.exists(path) and os.path.getsize(path) >= 65_536 else "a"
        with open(path, mode, encoding="utf-8") as log:
            log.write("{} callback_error\n".format(time.strftime("%Y-%m-%d %H:%M:%S")))
    except OSError:
        pass


def file_stamp(path):
    try:
        return os.stat(path).st_mtime_ns
    except (OSError, TypeError):
        return None


def encode_circle_link(path):
    path = os.path.realpath(path)
    if (os.path.dirname(path) == os.path.realpath(data_dir())
            and _BACKUP_NAME.fullmatch(os.path.basename(path))
            and os.path.basename(path).startswith("circle_")):
        return os.path.basename(path)
    return path


def resolve_circle_link(link):
    if link and link.startswith("circle_") and _BACKUP_NAME.fullmatch(link):
        return os.path.join(data_dir(), link)
    return link


def open_report(path):
    if os.name == "nt":
        os.startfile(path)


def _csv_text(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def export_personal(rows, path):
    try:
        if path.lower().endswith(".txt"):
            with open(path, "w", encoding="utf-8") as report:
                report.write("SpendSense personal transactions\n\n")
                for t in rows:
                    report.write("{}  {}  {}  {}  {}\n".format(
                        t["date"], t["type"], logic.money(t["amount"]), t["category"], t["note"]))
        else:
            with open(path, "w", newline="", encoding="utf-8-sig") as report:
                writer = csv.writer(report)
                writer.writerow(("Date", "Type", "Amount", "Category", "Note", "Shared"))
                for t in rows:
                    writer.writerow((t["date"], t["type"], "{:.2f}".format(t["amount"]),
                                     _csv_text(t["category"]), _csv_text(t["note"]),
                                     "Yes" if t["shared"] else "No"))
    except OSError:
        raise StorageError("Could not save the personal report.") from None


def export_circle(circle, year, month, path):
    try:
        if os.fspath(path).lower().endswith(".txt"):
            with open(path, "w", encoding="utf-8") as report:
                report.write(logic.report_text(circle, year, month))
        else:
            write_circle_csv(circle, year, month, path)
    except OSError:
        raise StorageError("Could not save the Circle report.") from None


def write_circle_csv(circle, year, month, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as report:
        writer = csv.writer(report)
        writer.writerows([_csv_text(cell) for cell in row]
                         for row in logic.circle_report_rows(circle, year, month))

