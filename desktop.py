"""SpendSense desktop application service. HTTP is limited to its own local window."""

import argparse
import copy
import ctypes
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ENGINE = HERE / "engine" if (HERE / "engine").is_dir() else HERE.parent / "spendsense_circle"
sys.path.insert(0, str(ENGINE))

import logic as L
import storage as S

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/icon.ico": ("Keepaside.ico" if (HERE / "web" / "Keepaside.ico").exists() else "SpendSense.ico", "image/x-icon"),
}
LIMIT = 256 * 1024


def field(args, key, default=""):
    value = args.get(key, default)
    if not isinstance(value, str) or len(value) > 4096:
        raise ValueError("Check the value in {}.".format(key.replace("_", " ")))
    return value.strip()


def number(args, key, zero=False):
    return L.parse_amount(field(args, key), allow_zero=zero)


def identifier(args, key="id"):
    value = args.get(key)
    if type(value) is not int or value <= 0:
        raise ValueError("Select a valid entry.")
    return value


def day(args, key="date"):
    value = field(args, key)
    try:
        result = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Enter a valid date.") from None
    if not 1900 <= result.year <= 2100 or value != result.isoformat():
        raise ValueError("Enter a date from 1900 to 2100.")
    return result


def month(args):
    value = field(args, "month", date.today().strftime("%Y-%m"))
    if not L.valid_month(value):
        raise ValueError("Choose a valid month.")
    return int(value[:4]), int(value[5:])


def path_field(args, extensions):
    path = Path(field(args, "path"))
    if not path.is_absolute() or path.suffix.lower() not in extensions:
        raise ValueError("Choose a local {} file.".format(" or ".join(extensions)))
    return str(path)


class Desktop:
    ACTIONS = {
        "state": "state", "create_profile": "create_profile", "select_profile": "select_profile",
        "unlock": "unlock", "lock": "lock", "settings": "settings_change", "pin": "pin_change",
        "personal_save": "personal_save", "personal_delete": "personal_delete",
        "personal_budget": "personal_budget", "category_budget": "category_budget",
        "goal": "goal", "recurring": "recurring",
        "circle_create": "circle_create", "circle_join": "circle_join", "circle_leave": "circle_leave",
        "circle_save": "circle_save", "circle_delete": "circle_delete", "circle_budget": "circle_budget",
        "allowance": "allowance", "bill": "bill", "settlement": "settlement",
        "undo": "undo", "export": "export", "open_file": "open_file",
        "pick": "pick", "backup_prepare": "backup_prepare", "backup_verify": "backup_verify",
        "backup_commit": "backup_commit", "backup_cancel": "backup_cancel", "close": "close",
    }
    PICKERS = {"open-circle", "open-backup", "open-settings", "save-backup", "save-report"}

    def __init__(self, launcher=None):
        self.profile = None
        self.pending_profile = None
        self.intro_played = False
        self.undo_item = None
        self.backup_item = None
        self.launcher = launcher
        self.quit = lambda: None
        self.mutex = threading.RLock()

    def dispatch(self, action, args):
        if not isinstance(action, str) or action not in self.ACTIONS or not isinstance(args, dict):
            raise ValueError("Unknown Keepaside action.")
        with self.mutex:
            return getattr(self, self.ACTIONS[action])(args)

    def require_profile(self):
        if self.profile is None:
            raise ValueError("Unlock a profile first.")
        return self.profile

    def personal(self):
        return S.load_personal(self.require_profile())[0]

    def change_personal(self, work):
        return S.update_personal(self.require_profile(), work)[1]

    def circle_path(self):
        return S.resolve_circle_link(self.personal()["circle_file"])

    def circle_data(self):
        path = self.circle_path()
        if not path:
            return None
        circle = S.load_circle(path)
        if L.member_by_id(circle, self.profile["id"]) is None:
            raise L.CircleError("This profile is not a member of the linked Circle.")
        return circle

    def change_circle(self, work, entry_date=None):
        pid = self.require_profile()["id"]
        path = self.circle_path()
        if not path:
            raise L.CircleError("Join a Circle first.")

        def commit(circle):
            if L.member_by_id(circle, pid) is None:
                raise L.CircleError("This profile is not a member of that Circle.")
            if entry_date is None:
                return work(circle), []
            y, m = entry_date.year, entry_date.month
            before = L.alert_levels(circle, pid, y, m)
            result = work(circle)
            return result, L.alert_messages(before, L.alert_levels(circle, pid, y, m))

        return S.update_circle(path, commit)

    def state(self, args):
        prefs = S.load_settings()
        today = date.today()
        result = {"settings": {k: prefs[k] for k in ("theme", "show_intro", "reduce_motion")},
                  "today": today.isoformat(), "profile": self.profile,
                  "native_picker": self.launcher is not None,
                  "local_circles": []}
        if self.profile is None:
            result["profiles"] = prefs["profiles"]
            return result
        result["pin_set"] = self.personal()["pin"] is not None
        y, m = month(args)
        result["month"] = L.month_key(y, m)
        if field(args, "space") == "circle":
            result["local_circles"] = [{"path": p, "name": n} for p, n in S.find_circles()]
            result["linked"] = self.circle_path() is not None
            try:
                circle = self.circle_data()
            except (S.StorageError, L.CircleError) as exc:
                result["circle_error"] = str(exc)
                return result
            if circle is None:
                return result
            current = L.circle_month_stats(circle, y, m)
            bill_rows = []
            for bill in circle["bills"]:
                key, due, status = L.bill_occurrence(bill, today)
                bill_rows.append(dict(bill, occurrence=key, due=due.isoformat(), status=status))
            result["circle"] = {
                "name": circle["name"], "organizer": circle["organizer"],
                "path": self.circle_path(), "budget": L.month_budget(circle, y, m),
                "setting_budget": circle["budget"], "stats": current,
                "members": circle["members"], "rows": L.filter_circle(circle, y, m),
                "bills": bill_rows, "settlements": circle["settlements"],
                "activity": list(reversed(circle["activity"])),
                "outstanding": L.suggested_settlements(circle),
                "series": [[L.month_key(yr, mon), L.circle_month_stats(circle, yr, mon)["spent"],
                            L.month_budget(circle, yr, mon)] for yr, mon in L.six_months(y, m)],
            }
        else:
            p = self.personal()
            rows = p["transactions"]
            income, spent, categories = L.personal_month_totals(rows, y, m)
            balance = round(sum(t["amount"] * (1 if t["type"] == "income" else -1) for t in rows), 2)
            reserved = round(sum(g["saved"] for g in p["goals"]), 2)
            series = []
            for yr, mon in L.six_months(y, m):
                inc, exp, _ = L.personal_month_totals(rows, yr, mon)
                series.append((L.month_key(yr, mon), inc, exp))
            result["personal"] = {
                "rows": rows, "income": income, "spent": spent, "categories": categories,
                "balance": balance, "reserved": reserved, "budget": L.month_budget(p, y, m),
                "setting_budget": p["budget"], "category_budgets": p["category_budgets"],
                "goals": p["goals"], "recurring": p["recurring"], "linked": bool(p["circle_file"]),
                "series": series, "insights": L.personal_insights(rows, y, m),
            }
        return result

    def create_profile(self, args):
        if self.profile is not None:
            raise ValueError("Go to the profile picker to add another person.")
        def create(settings):
            profile = S.add_profile(settings, field(args, "name"))
            profile["id"] += "-" + secrets.token_hex(5)
            return dict(profile)
        _, profile = S.update_settings(create)
        return self.finish_unlock(profile)

    def select_profile(self, args):
        pid = field(args, "id")
        profile = next((p for p in S.load_settings()["profiles"] if p["id"] == pid), None)
        if profile is None:
            raise ValueError("That profile is unavailable.")
        self.lock({})
        data, warning = S.load_personal(profile)
        if data["pin"]:
            self.pending_profile = profile
            return {"needs_pin": True, "name": profile["name"]}
        return self.finish_unlock(profile, warning)

    def unlock(self, args):
        if self.pending_profile is None:
            raise ValueError("Choose a profile first.")
        profile = self.pending_profile
        def check(data):
            if not data["pin"]:
                return True, 0
            return L.verify_pin(data["pin"], field(args, "pin"), time.time())
        _, (ok, delay), warning = S.update_personal(profile, check)
        if not ok:
            raise ValueError("Try again in {} seconds.".format(delay) if delay else "Incorrect PIN.")
        return self.finish_unlock(profile, warning)

    def finish_unlock(self, profile, warning=None):
        _, count, extra = S.update_personal(profile, lambda p: L.generate_recurring(p, date.today()))
        prefs, _ = S.update_settings(lambda saved: saved.update(last=profile["id"]))
        self.profile = profile
        self.pending_profile = None
        intro = not self.intro_played and prefs["show_intro"] and not prefs["reduce_motion"]
        self.intro_played = True
        return {"intro": intro, "notice": warning or extra or (
            "{} scheduled transaction(s) added.".format(count) if count else None)}

    def lock(self, _args):
        self.profile = self.pending_profile = self.undo_item = self.backup_item = None
        return {}

    def settings_change(self, args):
        prefs = {}
        if args.get("theme") in ("light", "dark"):
            prefs["theme"] = args["theme"]
        if self.profile is not None:
            for key in ("show_intro", "reduce_motion"):
                if isinstance(args.get(key), bool):
                    prefs[key] = args[key]
        S.update_settings(lambda saved: saved.update(prefs))
        return {}

    def pin_change(self, args):
        new, repeat = field(args, "pin"), field(args, "confirm")
        if new != repeat:
            raise ValueError("The new PIN entries do not match.")
        replacement = L.pin_record(new) if new else None
        def change(data):
            if data["pin"]:
                ok, delay = L.verify_pin(data["pin"], field(args, "current"), time.time())
                if not ok:
                    return "Try again in {} seconds.".format(delay) if delay else "Incorrect PIN."
            data["pin"] = replacement
            return None
        error = self.change_personal(change)
        if error:
            raise ValueError(error)
        return {"notice": "Profile PIN updated."}

    def personal_save(self, args):
        kind, category = field(args, "type"), field(args, "category")
        when = day(args)
        key = identifier(args) if args.get("id") is not None else None
        share = key is None and kind == "expense" and args.get("share") is True
        record = {"type": kind, "amount": number(args, "amount"), "category": category,
                  "date": when.isoformat(), "note": L.clean_note(field(args, "note"))}

        def change(data):
            existing = next((t for t in data["transactions"] if t["id"] == key), None)
            cats = L.EXPENSE_CATS if kind == "expense" else L.INCOME_CATS
            legacy_category = existing and existing["type"] == kind and existing["category"] == category
            if kind not in ("income", "expense") or (category not in cats and not legacy_category):
                raise ValueError("Choose a valid type and category.")
            before = L.category_budget_level(data, category, when) if kind == "expense" else 0
            if key is None:
                target = dict(record, id=data["next_id"], shared=False)
                L.restore_entry(data, target)
            elif existing is None:
                raise ValueError("This transaction is no longer available.")
            else:
                existing.update(record)
                target = existing
            after = L.category_budget_level(data, category, when) if kind == "expense" else 0
            return target["id"], after > before, S.resolve_circle_link(data["circle_file"])

        txn_id, warning, linked = self.change_personal(change)
        notices = ["Transaction saved."]
        if warning:
            notices.append("Your {} spending crossed a category budget threshold.".format(category))
        if share and linked:
            try:
                _, alerts = self.change_circle(lambda circle: L.add_circle_txn(
                    circle, "expense", self.profile["id"], record["amount"], category,
                    record["note"], when), when)
                def mark(data):
                    for item in data["transactions"]:
                        if item["id"] == txn_id:
                            item["shared"] = True
                            break
                try:
                    self.change_personal(mark)
                except S.StorageError:
                    notices.append("The Circle copy was saved. The private Shared marker could not be updated.")
                else:
                    notices.append("A copy was added to the Circle.")
                notices.extend(alerts)
            except (L.CircleError, S.StorageError) as exc:
                notices.append("The Circle copy failed. " + str(exc))
        return {"notice": " ".join(notices)}

    def remove_record(self, data, key):
        for i, item in enumerate(data["transactions"]):
            if item["id"] == key:
                return data["transactions"].pop(i)
        raise ValueError("That entry no longer exists.")

    def offer_undo(self, kind, entry, path=None):
        token = secrets.token_urlsafe(18)
        self.undo_item = (token, time.monotonic() + 5, self.profile["id"], kind, entry, path)
        return {"notice": "Entry deleted.", "undo": token}

    def personal_delete(self, args):
        entry = self.change_personal(lambda data: self.remove_record(data, identifier(args)))
        return self.offer_undo("personal", entry)

    def undo(self, args):
        token, pid = field(args, "token"), self.require_profile()["id"]
        item = self.undo_item
        if not item or token != item[0] or time.monotonic() >= item[1] or pid != item[2]:
            raise ValueError("The Undo window has expired.")
        _, _, _, space, entry, path = item
        if space == "personal":
            self.change_personal(lambda data: L.restore_entry(data, entry))
        elif self.circle_path() != path:
            raise ValueError("The linked Circle has changed.")
        else:
            self.change_circle(lambda circle: L.restore_circle_txn(circle, entry, pid))
        self.undo_item = None
        return {"notice": "Entry restored."}

    def personal_budget(self, args):
        total = number(args, "amount", True)
        self.change_personal(lambda data: L.set_monthly_budget(data, total))
        return {"notice": "Monthly budget saved."}

    def category_budget(self, args):
        category, total = field(args, "category"), number(args, "amount", True)
        self.change_personal(lambda data: L.set_category_budget(data, category, total))
        return {"notice": "Category budget saved."}

    def goal(self, args):
        operation, key = field(args, "operation"), field(args, "id")
        def change(data):
            if operation == "add":
                return L.add_goal(data, field(args, "name"), number(args, "amount"))
            if operation in ("allocate", "release"):
                return L.allocate_goal(data, key, number(args, "amount") * (-1 if operation == "release" else 1))
            if operation == "remove":
                data["goals"] = [goal for goal in data["goals"] if goal["id"] != key]
                return None
            raise ValueError("Choose a savings action.")
        self.change_personal(change)
        return {"notice": "Savings goals updated."}

    def recurring(self, args):
        operation, key = field(args, "operation"), field(args, "id")
        def change(data):
            if operation == "remove":
                data["recurring"] = [item for item in data["recurring"] if item["id"] != key]
                return 0
            due = identifier(args, "due_day")
            kind, amount = field(args, "type"), number(args, "amount")
            category, note = field(args, "category"), field(args, "note")
            today = date.today()
            if operation == "add":
                L.add_recurring(data, kind, amount, category, note, due, day(args, "starts"))
            elif operation == "edit":
                L.generate_recurring(data, today)
                L.edit_recurring(data, key, kind, amount, category, note, due)
            else:
                raise ValueError("Choose a schedule action.")
            return L.generate_recurring(data, today)
        count = self.change_personal(change)
        return {"notice": "Schedule saved." + (" {} due entries added.".format(count) if count else "")}

    def circle_create(self, args):
        p = self.require_profile()
        if self.circle_path():
            raise ValueError("Leave the linked Circle before creating another.")
        name = L.clean_name(field(args, "name"), "Circle name", 32)
        budget = number(args, "amount", True)
        path = S.create_circle_file(L.new_circle(name, p["id"], p["name"], budget))
        self.change_personal(lambda data: data.update(circle_file=S.encode_circle_link(path)))
        return {"notice": "Circle created."}

    def circle_join(self, args):
        p = self.require_profile()
        path = path_field(args, (".json",))
        S.update_circle(path, lambda circle: L.add_member(circle, p["id"], p["name"]))
        self.change_personal(lambda data: data.update(circle_file=S.encode_circle_link(path)))
        return {"notice": "Circle linked."}

    def circle_leave(self, _args):
        self.change_personal(lambda data: data.update(circle_file=None))
        self.undo_item = None
        return {"notice": "Circle unlinked from this profile."}

    def circle_save(self, args):
        p = self.require_profile()
        kind, amount, when = field(args, "kind"), number(args, "amount"), day(args)
        category, note = field(args, "category"), field(args, "note")
        key = identifier(args) if args.get("id") is not None else None
        mode = field(args, "split") or None
        if mode not in (None, "equal", "exact", "percentage"):
            raise ValueError("Choose a valid split method.")
        shares = args.get("shares", {})
        if not isinstance(shares, dict) or any(not isinstance(v, str) for v in shares.values()):
            raise ValueError("Enter valid shares.")
        def change(circle):
            if key is not None:
                return L.edit_circle_txn(circle, key, p["id"], amount, category, note, when, mode, shares)
            if kind == "contribution":
                return L.add_circle_txn(circle, kind, p["id"], amount, category, note, when)
            if kind != "expense":
                raise ValueError("Choose an entry type.")
            return L.add_split_expense(circle, p["id"], amount, category, note, when, mode, shares)
        _, alerts = self.change_circle(change, when)
        return {"notice": "Circle entry saved." + (" " + " ".join(alerts) if alerts else "")}

    def circle_delete(self, args):
        pid, path = self.require_profile()["id"], self.circle_path()
        entry, _ = self.change_circle(lambda circle: L.delete_circle_txn(circle, identifier(args), pid))
        return self.offer_undo("circle", entry, path)

    def circle_budget(self, args):
        actor = self.require_profile()["id"]
        self.change_circle(lambda circle: L.set_circle_budget(circle, actor, number(args, "amount", True)))
        return {"notice": "Shared budget saved."}

    def allowance(self, args):
        actor = self.require_profile()["id"]
        self.change_circle(lambda circle: L.set_allowance(
            circle, actor, field(args, "member"), number(args, "amount", True)))
        return {"notice": "Allowance updated."}

    def bill(self, args):
        actor = self.require_profile()["id"]
        op = field(args, "operation")
        today = date.today()
        def change(circle):
            if op == "pay":
                return L.mark_bill_paid(circle, identifier(args), actor, today, field(args, "occurrence"))
            if op == "remove":
                return L.remove_bill(circle, actor, identifier(args))
            name = L.clean_name(field(args, "name"), "Bill name", 30)
            amount, due, category = number(args, "amount"), identifier(args, "due_day"), field(args, "category")
            if op == "add":
                return L.add_bill(circle, actor, name, amount, due, category, today)
            if op == "edit":
                return L.edit_bill(circle, actor, identifier(args), name, amount, due, category)
            raise ValueError("Choose a bill action.")
        _, alerts = self.change_circle(change, today if op == "pay" else None)
        return {"notice": ("Bill paid and recorded." if op == "pay" else "Bills updated.")
                + (" " + " ".join(alerts) if alerts else "")}

    def settlement(self, args):
        actor = self.require_profile()["id"]
        self.change_circle(lambda circle: L.record_settlement(circle, actor, field(args, "payer"),
                           field(args, "recipient"), L.to_paise(number(args, "amount")), date.today()))
        return {"notice": "Settlement recorded."}

    def export(self, args):
        path = path_field(args, (".csv", ".txt"))
        if field(args, "space") == "circle":
            circle = self.circle_data()
            if not circle:
                raise ValueError("Link a Circle first.")
            S.export_circle(circle, *month(args), path)
        else:
            rows = self.personal()["transactions"]
            rows = L.personal_history(rows, field(args, "month_filter"), field(args, "category"),
                                      field(args, "type"), field(args, "query"), field(args, "sort", "Newest"))
            S.export_personal(rows, path)
        return {"notice": "Report saved.", "report": path}

    def open_file(self, args):
        self.require_profile()
        S.open_report(path_field(args, (".csv", ".txt")))
        return {}

    def pick(self, args):
        kind = field(args, "kind")
        if kind not in self.PICKERS or (kind != "open-settings" and self.profile is None):
            raise ValueError("This file picker is unavailable.")
        if self.launcher is None:
            raise ValueError("Enter a file path when running outside the Windows launcher.")
        response = subprocess.run([str(self.launcher), "--pick", kind], capture_output=True,
                                  text=True, encoding="utf-8", check=False,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if response.returncode not in (0, 1):
            raise ValueError("Windows could not open the file picker.")
        return {"path": response.stdout.strip()}

    def backup_prepare(self, args):
        mode = field(args, "mode")
        self.backup_item = None
        if mode == "import":
            if self.profile is not None or S.load_settings()["profiles"]:
                raise ValueError("Import V3 data from the empty profile picker.")
            path = path_field(args, (".json",))
            payloads = self.import_payloads(Path(path))
            protected = []
        elif mode in ("export", "restore"):
            actor = self.require_profile()["id"]
            path = path_field(args, (".zip",))
            payloads = S.inspect_backup(path) if mode == "restore" else None
            protected = []
            for profile in S.backup_profiles():
                if profile["id"] == actor:
                    continue
                if payloads is not None and "personal_{}.json".format(profile["id"]) not in payloads:
                    continue
                try:
                    data, _ = S.load_personal(profile)
                except S.InvalidPinError:
                    if mode == "restore":
                        continue
                    raise
                if data["pin"]:
                    protected.append(profile)
        else:
            raise ValueError("Choose a backup action.")
        self.backup_item = {"mode": mode, "path": path, "payloads": payloads, "protected": protected}
        return self.backup_preview()

    def import_payloads(self, settings_path):
        if settings_path.name.lower() != "settings.json":
            raise ValueError("Choose settings.json from the old data folder.")
        source = settings_path.parent
        if source.resolve() == Path(S.data_dir()).resolve():
            raise ValueError("Choose a different data folder.")
        files = sorted(path for path in source.iterdir()
                       if path.is_file() and not path.is_symlink() and S._BACKUP_NAME.fullmatch(path.name))
        if len(files) > 1000 or sum(path.stat().st_size for path in files) > S._BACKUP_LIMIT:
            raise ValueError("The selected data folder is too large.")
        result = {path.name: S._backup_payload(path.name, S.read_json(path)) for path in files}
        if not result.get("settings.json", {}).get("profiles"):
            raise ValueError("The selected folder has no SpendSense profiles.")
        for name, personal in result.items():
            if name.startswith("personal_") and personal.get("circle_file"):
                link = Path(personal["circle_file"])
                if link.name in result and (not link.is_absolute() or link.parent.resolve() == source.resolve()):
                    personal["circle_file"] = link.name
        return result

    def backup_preview(self):
        item = self.backup_item
        if item is None:
            raise ValueError("Start a backup operation first.")
        payloads = item["payloads"] or {}
        return {"mode": item["mode"], "profiles": sum(k.startswith("personal_") for k in payloads),
                "circles": sum(k.startswith("circle_") for k in payloads),
                "settings_included": "settings.json" in payloads,
                "verify": item["protected"][0]["name"] if item["protected"] else None}

    def backup_verify(self, args):
        if not self.backup_item or not self.backup_item["protected"]:
            raise ValueError("No additional profile verification is needed.")
        profile = self.backup_item["protected"][0]
        pin = field(args, "pin")
        _, (ok, delay), _ = S.update_personal(profile, lambda data: L.verify_pin(
            data["pin"], pin, time.time()) if data["pin"] else (True, 0))
        if not ok:
            raise ValueError("Try again in {} seconds.".format(delay) if delay else "Incorrect PIN.")
        self.backup_item["protected"].pop(0)
        return self.backup_preview()

    def backup_commit(self, _args):
        item = self.backup_item
        if item is None or item["protected"]:
            raise ValueError("Complete the preview and required PIN checks first.")
        if item["mode"] == "export":
            S.export_backup(item["path"])
            self.backup_item = None
            return {"notice": "Backup saved."}
        S.restore_backup(copy.deepcopy(item["payloads"]))
        self.lock({})
        return {"notice": "Profile data imported." if item["mode"] == "import" else "Backup restored."}

    def backup_cancel(self, _args):
        self.backup_item = None
        return {}

    def close(self, _args):
        self.lock({})
        threading.Thread(target=self.quit, daemon=True).start()
        return {}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, app):
        super().__init__(("127.0.0.1", 0), LocalHandler)
        self.token = secrets.token_urlsafe(32)
        self.app = app
        self.origin = "http://127.0.0.1:{}".format(self.server_port)
        app.quit = self.shutdown


class LocalHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        pass

    def send(self, code, body, mime):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def respond(self, code, obj):
        self.send(code, json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                  "application/json; charset=utf-8")

    def trusted_host(self):
        return self.headers.get("Host") == self.server.origin.removeprefix("http://")

    def do_GET(self):
        route = STATIC.get(urlsplit(self.path).path)
        if not self.trusted_host() or route is None:
            self.respond(404, {"error": "Page unavailable."})
            return
        name, mime = route
        try:
            self.send(200, (HERE / "web" / name).read_bytes(), mime)
        except OSError:
            self.respond(404, {"error": "Application files are missing."})

    def do_POST(self):
        origin = self.headers.get("Origin")
        token = self.headers.get("X-SpendSense-Key", "")
        if (not self.trusted_host() or self.path != "/api"
                or (origin is not None and origin != self.server.origin)
                or not secrets.compare_digest(token.encode("utf-8"), self.server.token.encode("utf-8"))):
            self.respond(403, {"error": "Open Keepaside from its launcher."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= LIMIT or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request.")
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict):
                raise ValueError("Invalid request.")
            result = self.server.app.dispatch(request.get("action"), request.get("args", {}))
            self.respond(200, result)
        except (ValueError, L.CircleError, S.StorageError) as exc:
            self.respond(400, {"error": str(exc)})
        except OSError:
            self.respond(400, {"error": "Windows could not complete the file operation."})
        except Exception:
            S.log_failure()
            self.respond(500, {"error": "Something went wrong. Try again. A diagnostic event was saved."})


def find_browser():
    locations = ((r"Microsoft\Edge\Application\msedge.exe", "PROGRAMFILES(X86)"),
                 (r"Microsoft\Edge\Application\msedge.exe", "PROGRAMFILES"),
                 (r"Google\Chrome\Application\chrome.exe", "PROGRAMFILES"),
                 (r"Google\Chrome\Application\chrome.exe", "LOCALAPPDATA"))
    for name, env in locations:
        root = os.environ.get(env)
        if root and (Path(root) / name).is_file():
            return str(Path(root) / name)
    return None


def message(text):
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, "Keepaside", 0x10)
    else:
        print(text, file=sys.stderr)


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help="Start the local service without a window.")
    parser.add_argument("--launcher", type=Path)
    args = parser.parse_args()
    os.environ.setdefault("SPENDSENSE_DATA", str(HERE / "data"))
    app = Desktop(args.launcher)
    with LocalServer(app) as server:
        url = server.origin + "/#" + server.token
        if args.serve:
            print(url, flush=True)
            server.serve_forever()
            return 0
        browser = find_browser()
        if not browser:
            message("Install Microsoft Edge or Google Chrome to open the Keepaside window.")
            return 1
        with tempfile.TemporaryDirectory(prefix="spendsense-window-", ignore_cleanup_errors=True) as profile:
            process = subprocess.Popen([browser, "--app=" + url, "--user-data-dir=" + profile,
                                        "--no-first-run", "--no-default-browser-check",
                                        "--disable-background-mode", "--disable-background-networking",
                                        "--disable-sync", "--window-size=1310,900",
                                        "--disable-features=msEdgeSidebarV2"])
            def wait_for_window():
                process.wait()
                server.shutdown()
            threading.Thread(target=wait_for_window, daemon=True).start()
            server.serve_forever()
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
    return 0


if __name__ == "__main__":
    sys.exit(run())

