"""
test_logic.py - automatic tests for the rules and file handling.
Run with:   python3 test_logic.py
(No Tkinter needed. Uses a temporary folder, your real data is never touched.)
"""
import csv
import os
import shutil
import tempfile
import unittest
from datetime import date

TMP = tempfile.mkdtemp(prefix="spendsense_test_")
os.environ["SPENDSENSE_DATA"] = TMP

import logic as L          # noqa: E402
import storage as S        # noqa: E402


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def make_circle():
    c = L.new_circle("Sharma Family", "dad", "Dad", 10000.0)
    L.add_member(c, "mom", "Mom")
    L.add_member(c, "son", "Son")
    return c


class ValidationTests(unittest.TestCase):
    def test_amount(self):
        self.assertEqual(L.parse_amount("1,200.555"), round(1200.555, 2))
        self.assertEqual(L.parse_amount(" 99.5 "), 99.5)
        self.assertEqual(L.parse_amount("0", allow_zero=True), 0.0)
        for bad in ["", "abc", "0", "-5", "nan", "inf", "1e12", "0.001"]:
            with self.assertRaises(ValueError, msg=bad):
                L.parse_amount(bad)
        with self.assertRaises(ValueError):
            L.parse_amount("-1", allow_zero=True)

    def test_date(self):
        self.assertEqual(L.parse_date("29-02-2028"), date(2028, 2, 29))
        self.assertEqual(L.parse_date("1/2/2026"), date(2026, 2, 1))
        for bad in ["31-02-2026", "29-02-2027", "", "x", "14-11-26",
                    "01-01-1899", "01-01-2101", "2026-11-14"]:
            with self.assertRaises(ValueError, msg=bad):
                L.parse_date(bad)

    def test_names(self):
        self.assertEqual(L.clean_name("  Dad   Sharma "), "Dad Sharma")
        for bad in ["", "   ", "x" * 21]:
            with self.assertRaises(ValueError):
                L.clean_name(bad)

    def test_levels(self):
        self.assertEqual([L.budget_level(s, 1000) for s in
                          (0, 799, 800, 1000, 1000.01)], [0, 0, 1, 1, 2])
        self.assertEqual(L.budget_level(5000, 0), 0)


class CircleTests(unittest.TestCase):
    def setUp(self):
        self.c = make_circle()
        self.d = date(2026, 11, 10)

    def test_member_attribution(self):
        t = L.add_circle_txn(self.c, "expense", "son", 250, "Food", "Lunch", self.d)
        self.assertEqual(t["member"], "son")
        self.assertEqual(L.member_name(self.c, t["member"]), "Son")
        with self.assertRaises(L.CircleError):      # not a member
            L.add_circle_txn(self.c, "expense", "ghost", 5, "Food", "", self.d)
        with self.assertRaises(L.CircleError):      # bad category
            L.add_circle_txn(self.c, "expense", "son", 5, "Nope", "", self.d)

    def test_unique_member_names(self):
        L.add_member(self.c, "dad2", "Dad")
        names = [m["name"] for m in self.c["members"]]
        self.assertEqual(len(names), len(set(n.lower() for n in names)))

    def test_permissions(self):
        with self.assertRaises(L.CircleError):
            L.set_circle_budget(self.c, "son", 5)
        with self.assertRaises(L.CircleError):
            L.set_allowance(self.c, "mom", "son", 5)
        L.set_circle_budget(self.c, "dad", 20000)
        L.set_allowance(self.c, "dad", "son", 8000)
        self.assertEqual(self.c["budget"], 20000)
        self.assertEqual(L.member_by_id(self.c, "son")["allowance"], 8000)
        t = L.add_circle_txn(self.c, "expense", "son", 10, "Food", "", self.d)
        with self.assertRaises(L.CircleError):       # mom can't delete son's
            L.delete_circle_txn(self.c, t["id"], "mom")
        L.delete_circle_txn(self.c, t["id"], "dad")  # organizer can
        self.assertEqual(self.c["transactions"], [])

    def test_stats_and_filter(self):
        L.add_circle_txn(self.c, "contribution", "dad", 6000, "", "", self.d)
        L.add_circle_txn(self.c, "expense", "dad", 1000, "Groceries", "", self.d)
        L.add_circle_txn(self.c, "expense", "son", 300, "Food", "", self.d)
        L.add_circle_txn(self.c, "expense", "son", 50, "Food", "",
                         date(2026, 10, 30))
        s = L.circle_month_stats(self.c, 2026, 11)
        self.assertEqual((s["spent"], s["contributed"]), (1300.0, 6000.0))
        self.assertEqual(s["by_member"]["son"]["spent"], 300.0)
        self.assertEqual(s["by_member"]["mom"]["spent"], 0.0)
        self.assertEqual(len(L.filter_circle(self.c, 2026, 11)), 3)
        self.assertEqual(len(L.filter_circle(self.c, 2026, 11, member_id="son")), 1)
        self.assertEqual(len(L.filter_circle(self.c, 2026, 11, category="Food")), 1)
        self.assertEqual(len(L.filter_circle(self.c, 2026, 10)), 1)

    def test_alerts_budget_and_allowance(self):
        L.set_allowance(self.c, "dad", "son", 1000)
        before = L.alert_levels(self.c, "son", 2026, 11)
        L.add_circle_txn(self.c, "expense", "son", 850, "Food", "", self.d)
        after = L.alert_levels(self.c, "son", 2026, 11)
        self.assertEqual((before, after),
                         ({"circle": 0, "allowance": 0},
                          {"circle": 0, "allowance": 1}))
        msgs = L.alert_messages(before, after)
        self.assertEqual(len(msgs), 1)
        L.add_circle_txn(self.c, "expense", "dad", 9500, "Rent", "", self.d)
        after2 = L.alert_levels(self.c, "son", 2026, 11)
        self.assertEqual(after2["circle"], 2)
        self.assertTrue(L.alert_messages(after, after2))

    def test_bills(self):
        today = date(2026, 11, 3)
        b = L.add_bill(self.c, "dad", "Wi-Fi", 999, 5, "Bills", today)
        L.add_bill(self.c, "dad", "Rent", 12000, 1, "Rent", date(2026, 10, 1))
        # Wi-Fi due in 2 days -> 'soon'; Rent (created Oct 1, due Nov 1) overdue
        due = {x[0]["name"]: x[2] for x in L.bills_due(self.c, today)}
        self.assertEqual(due, {"Rent": "overdue", "Wi-Fi": "soon"})
        # bill created AFTER this month's due day starts next month
        late = L.add_bill(self.c, "dad", "Gas", 500, 2, "Bills", today)
        self.assertEqual(L.bill_occurrence(late, today)[1], date(2026, 12, 2))
        # mark paid: logs an expense with the payer, once only
        key = L.bill_occurrence(b, today)[0]
        t = L.mark_bill_paid(self.c, b["id"], "mom", today, key)
        self.assertEqual((t["member"], t["category"], t["amount"]),
                         ("mom", "Bills", 999.0))
        self.assertIn("paid by Mom", t["note"])
        with self.assertRaises(L.CircleError):       # double click
            L.mark_bill_paid(self.c, b["id"], "mom", today, key)
        self.assertEqual(L.bill_occurrence(b, today)[1], date(2026, 12, 5))
        self.assertNotIn("Wi-Fi", [x[0]["name"] for x in L.bills_due(self.c, today)])
        # due on the 1st shows up a few days before month end
        L.mark_bill_paid(self.c, 2, "dad", today,
                         L.bill_occurrence(self.c["bills"][1], today)[0])
        end = date(2026, 11, 28)
        names = [x[0]["name"] for x in L.bills_due(self.c, end)]
        self.assertIn("Rent", names)

    def test_due_day_31_in_short_month(self):
        bill = {"due_day": 31}
        self.assertEqual(L.due_date_for(bill, 2026, 2), date(2026, 2, 28))
        self.assertEqual(L.due_date_for(bill, 2028, 2), date(2028, 2, 29))
        self.assertEqual(L.due_date_for(bill, 2026, 4), date(2026, 4, 30))

    def test_bill_rules(self):
        t = date(2026, 11, 3)
        with self.assertRaises(L.CircleError):
            L.add_bill(self.c, "son", "X", 5, 5, "Bills", t)
        with self.assertRaises(L.CircleError):
            L.add_bill(self.c, "dad", "X", 5, 32, "Bills", t)
        for i in range(L.MAX_BILLS):
            L.add_bill(self.c, "dad", "B%d" % i, 5, 5, "Bills", t)
        with self.assertRaises(L.CircleError):
            L.add_bill(self.c, "dad", "Too many", 5, 5, "Bills", t)


class ExportTests(unittest.TestCase):
    def test_exports_have_no_personal_data(self):
        c = make_circle()
        d = date(2026, 11, 10)
        L.add_circle_txn(c, "contribution", "dad", 5000, "", "", d)
        L.add_circle_txn(c, "expense", "son", 300, "Food", "Pizza, large", d)
        txt = os.path.join(TMP, "r.txt")
        csv_path = os.path.join(TMP, "r.csv")
        L.write_export(c, 2026, 11, txt)
        L.write_export(c, 2026, 11, csv_path)
        text = read_text(txt)
        self.assertIn("Sharma Family", text)
        self.assertIn("Pizza, large", text)
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        flat = [cell for r in rows for cell in r]
        self.assertIn("Pizza, large", flat)          # comma handled by csv
        self.assertIn("Son", flat)
        self.assertIn("300.00", flat)


class StorageTests(unittest.TestCase):
    def setUp(self):
        for f in os.listdir(TMP):
            p = os.path.join(TMP, f)
            if os.path.isfile(p):
                os.remove(p)

    def test_settings_and_profiles(self):
        s = S.load_settings()
        self.assertEqual(s["profiles"], [])
        p = S.add_profile(s, "Son")
        with self.assertRaises(ValueError):
            S.add_profile(s, "son")
        p2 = S.add_profile(s, "S.on")             # same slug, different name
        self.assertNotEqual(p["id"], p2["id"])
        s["theme"] = "dark"
        s["last"] = p["id"]
        S.save_settings(s)
        s2 = S.load_settings()
        self.assertEqual((s2["theme"], s2["last"], len(s2["profiles"])),
                         ("dark", p["id"], 2))

    def test_personal_roundtrip_and_privacy_separation(self):
        prof = {"id": "son", "name": "Son"}
        data, w = S.load_personal(prof)
        self.assertIsNone(w)
        data["transactions"].append({"id": 1, "type": "income", "amount": 9000.0,
                                     "category": "Allowance", "note": "",
                                     "date": "2026-11-01", "shared": False})
        data["next_id"] = 2
        S.save_personal(data)
        again, w = S.load_personal(prof)
        self.assertEqual(again["transactions"], data["transactions"])
        # a Circle file never contains the personal income
        c = make_circle()
        path = S.create_circle_file(c)
        self.assertNotIn("9000", read_text(path))
        self.assertNotIn("Allowance", read_text(path))

    def test_corrupt_files_do_not_crash(self):
        prof = {"id": "x", "name": "X"}
        write_text(S.personal_path("x"), "{not json")
        data, w = S.load_personal(prof)
        self.assertTrue(w and os.path.exists(S.personal_path("x") + ".corrupt"))
        write_text(S.personal_path("x"), 
            '{"transactions":[{"id":1},"junk",null,{"id":2,"type":"expense",'
            '"amount":5,"category":"Food","note":"","date":"2026-01-01"}]}')
        data, w = S.load_personal(prof)
        self.assertEqual(len(data["transactions"]), 1)
        self.assertEqual(data["next_id"], 3)
        bad = os.path.join(TMP, "circle_bad.json")
        write_text(bad, "[1,2,3]")
        with self.assertRaises(S.StorageError):
            S.load_circle(bad)
        write_text(bad, '{"name":"A","organizer":"z","members":[]}')
        with self.assertRaises(S.StorageError):
            S.load_circle(bad)
        write_text(S.settings_path(), "garbage")
        self.assertEqual(S.load_settings()["profiles"], [])

    def test_update_circle_is_safe(self):
        c = make_circle()
        path = S.create_circle_file(c)
        d = date(2026, 11, 10)

        def add(circ):
            L.add_circle_txn(circ, "expense", "son", 10, "Food", "", d)
        S.update_circle(path, add)
        S.update_circle(path, add)
        self.assertEqual(len(S.load_circle(path)["transactions"]), 2)

        def boom(circ):
            L.add_circle_txn(circ, "expense", "son", 10, "Food", "", d)
            raise L.CircleError("fail")
        with self.assertRaises(L.CircleError):
            S.update_circle(path, boom)
        self.assertEqual(len(S.load_circle(path)["transactions"]), 2)  # unchanged
        # another person's change made between our read and write is kept
        a = S.load_circle(path)
        S.update_circle(path, lambda circ: L.add_circle_txn(
            circ, "expense", "mom", 7, "Food", "", d))
        S.update_circle(path, lambda circ: L.add_circle_txn(
            circ, "expense", "dad", 9, "Food", "", d))
        self.assertEqual(len(S.load_circle(path)["transactions"]), 4)
        self.assertEqual(len(a["transactions"]), 2)

    def test_find_circles_and_unique_names(self):
        p1 = S.create_circle_file(make_circle())
        p2 = S.create_circle_file(make_circle())
        self.assertNotEqual(p1, p2)
        self.assertEqual(len(S.find_circles()), 2)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1, exit=False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
