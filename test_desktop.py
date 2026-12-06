"""Regression tests for the desktop service with isolated fictional data."""

import http.client
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import Desktop, LocalServer, L, S


class DesktopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        env = patch.dict(os.environ, {"SPENDSENSE_DATA": str(self.directory / "current")})
        env.start()
        self.addCleanup(env.stop)
        self.app = Desktop()
        self.day = L.date.today().isoformat()
        self.call = self.app.dispatch

    def profile(self, name):
        self.call("create_profile", {"name": name})
        return dict(self.app.profile)

    def transaction(self, kind="expense", amount="115", category="Food", **changes):
        data = {"type": kind, "amount": amount, "category": category, "date": self.day, "note": "Sample"}
        self.call("personal_save", dict(data, **changes))

    def test_personal_planning_and_reports(self):
        self.profile("Alex")
        self.transaction("income", "1000", "Salary", note="Private salary")
        self.transaction(note="Sample lunch")
        self.call("personal_budget", {"amount": "600"})
        self.call("category_budget", {"category": "Food", "amount": "250"})
        self.call("goal", {"operation": "add", "name": "Emergency", "amount": "400"})
        initial = self.call("state", {})["personal"]
        self.call("goal", {"operation": "allocate", "id": initial["goals"][0]["id"], "amount": "220"})
        self.call("recurring", {"operation": "add", "type": "income", "amount": "15",
                  "category": "Salary", "note": "Test schedule", "due_day": int(self.day[-2:]), "starts": self.day})
        result = self.call("state", {})["personal"]
        self.assertEqual((result["balance"], result["budget"], result["reserved"]), (900, 600, 220))
        self.assertEqual(len(result["series"]), 6)
        removed = self.call("personal_delete", {"id": result["rows"][0]["id"]})
        self.call("undo", {"token": removed["undo"]})
        self.assertEqual(len(self.call("state", {})["personal"]["rows"]), 3)
        report = self.directory / "report.csv"
        self.call("export", {"path": str(report), "type": "expense"})
        self.assertIn("Sample lunch", report.read_text(encoding="utf-8-sig"))
        self.assertNotIn("Private salary", report.read_text(encoding="utf-8-sig"))

    def test_shared_expenses_splits_roles_bills_and_settlements(self):
        actor = self.profile("Organizer")
        self.transaction("income","9000","Salary",note="Private salary")
        self.call("circle_create", {"name": "Household", "amount": "1000"})
        circle = self.call("state", {"space":"circle"})
        self.assertTrue(circle["linked"])
        self.assertNotIn("personal", circle)
        self.assertNotIn("Private salary", json.dumps(circle))
        path = circle["circle"]["path"]
        self.transaction(note="Private meal")
        self.transaction(note="Shared groceries", share=True)
        self.assertEqual(len(S.load_circle(path)["transactions"]), 1)
        self.call("lock", {})
        member = self.profile("Member")
        self.call("circle_join", {"path": path})
        with self.assertRaises(L.CircleError):
            self.call("circle_budget", {"amount":"100"})
        with self.assertRaises(L.CircleError):
            self.call("circle_save", {"kind":"expense","id":1,"amount":"46","category":"Food","date":self.day})
        self.call("lock", {})
        self.call("select_profile", {"id": actor["id"]})
        self.call("circle_save", {"kind":"expense","amount":"100","category":"Food","note":"Split meal",
                  "date":self.day,"split":"equal","shares":{actor["id"]:"0",member["id"]:"0"}})
        self.call("circle_save", {"kind":"expense","id":1,"amount":"150","category":"Groceries","date":self.day})
        self.call("settlement", {"payer":member["id"],"recipient":actor["id"],"amount":"50"})
        self.call("allowance", {"member":member["id"],"amount":"400"})
        self.call("bill", {"operation":"add","name":"Test internet","amount":"35","due_day":int(self.day[-2:]),"category":"Bills"})
        snapshot = self.call("state", {"space":"circle"})["circle"]
        bill = snapshot["bills"][0]
        payment = {"operation":"pay","id":bill["id"],"occurrence":bill["occurrence"]}
        self.call("bill",payment)
        with self.assertRaises(L.CircleError):
            self.call("bill",payment)
        deleted = self.call("circle_delete",{"id":1})
        self.call("undo",{"token":deleted["undo"]})
        end = self.call("state",{"space":"circle"})["circle"]
        self.assertEqual(end["stats"]["spent"],285)
        self.assertEqual(end["outstanding"],[])
        self.assertTrue(any(event["action"] == "Expense edited" for event in end["activity"]))
        self.assertNotIn("Private", Path(path).read_text(encoding="utf-8"))

    def test_pin_lifecycle_and_backup_requires_other_pin(self):
        alice = self.profile("Alice")
        self.call("pin", {"pin":"0042","confirm":"0042"})
        self.call("lock", {})
        self.assertTrue(self.call("select_profile",{"id":alice["id"]})["needs_pin"])
        self.assertIsNone(self.call("state",{})["profile"])
        with self.assertRaisesRegex(ValueError,"Incorrect PIN"):
            self.call("unlock",{"pin":"0043"})
        self.call("unlock",{"pin":"0042"})
        self.call("lock",{})
        self.profile("Ben")
        backup = self.directory / "backup.zip"
        self.assertEqual(self.call("backup_prepare",{"mode":"export","path":str(backup)})["verify"],"Alice")
        with self.assertRaises(ValueError):
            self.call("backup_commit",{})
        self.assertFalse(backup.exists())
        self.call("backup_verify",{"pin":"0042"})
        self.call("backup_commit",{})
        self.assertTrue(backup.exists())
        preview = self.call("backup_prepare",{"mode":"restore","path":str(backup)})
        self.assertEqual(preview["profiles"],2)
        self.assertEqual(preview["verify"],"Alice")
        self.call("backup_verify",{"pin":"0042"})
        self.call("backup_commit",{})
        self.assertIsNone(self.call("state",{})["profile"])
        self.call("select_profile",{"id":alice["id"]})
        self.call("unlock",{"pin":"0042"})
        self.call("pin", {"current":"0042","pin":"","confirm":""})
        self.assertFalse(self.call("state",{})["pin_set"])

    def test_import_preserves_legacy_files_and_relocates_owned_circle(self):
        old = self.directory / "previous-install"
        actor = {"id":"example","name":"Example"}
        settings = {"profiles":[actor],"theme":"light","last":"example"}
        circle = L.new_circle("Family","example","Example")
        p = {"version":1,"profile":actor,"budget":675,"transactions":[],"next_id":9,
             "circle_file":str(old / "circle_family.json")}
        S.atomic_write(old / "settings.json",settings)
        S.atomic_write(old / "circle_family.json",circle)
        S.atomic_write(old / "personal_example.json",p)
        preview = self.call("backup_prepare",{"mode":"import","path":str(old / "settings.json")})
        self.assertEqual((preview["profiles"],preview["circles"]),(1,1))
        self.call("backup_commit",{})
        self.call("select_profile",{"id":"example"})
        self.assertEqual(self.call("state",{})["personal"]["setting_budget"],675)
        self.assertEqual(self.call("state",{"space":"circle"})["circle"]["name"],"Family")
        self.assertEqual(S.read_json(old / "personal_example.json"),p)

    def test_local_api_requires_launch_token_and_matching_origin(self):
        with LocalServer(self.app) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                def request(token, origin=None):
                    headers = {"X-SpendSense-Key":token,"Content-Type":"application/json"}
                    if origin:
                        headers["Origin"] = origin
                    with http_client(server.server_port) as client:
                        client.request("POST","/api",json.dumps({"action":"state"}),headers)
                        response = client.getresponse()
                        return response.status, json.load(response)
                self.assertEqual(request("wrong")[0],403)
                self.assertEqual(request(server.token,"http://example.invalid")[0],403)
                self.assertEqual(request(server.token,server.origin)[0],200)
                with http_client(server.server_port) as client:
                    client.request("GET","/")
                    response = client.getresponse()
                    self.assertEqual(response.status,200)
                    self.assertEqual(response.getheader("Cache-Control"),"no-store")
                    page = response.read().decode("utf-8")
                    self.assertIn("Keepaside", page)
                    self.assertIn("Your money. Made simple.", page)
            finally:
                server.shutdown()
                worker.join(5)

class http_client:
    def __init__(self, port):
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)

    def __enter__(self):
        return self.connection

    def __exit__(self, *_args):
        self.connection.close()


if __name__ == "__main__":
    unittest.main()
