import unittest
from contextlib import redirect_stdout
from io import StringIO
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import alerts as a


class Rules(unittest.TestCase):
    def setUp(self):
        self.folder = None
        self.rows = {}
        self.points = [{"name": a.CONTACT, "type": "discord"}]
        self.values = ["0"]
        self.output = StringIO()

    def api(self, url, data=None):
        if url.endswith("/contact-points"):
            return self.points
        if url.endswith("/alert-rules"):
            if data:
                self.assertNotIn(data["uid"], self.rows)
                self.rows[data["uid"]] = data
            return list(self.rows.values())
        if "folders" in url:
            if data:
                self.folder = data
            if not self.folder:
                self.missing = HTTPError(url, 404, "missing", {}, None)
                raise self.missing
            return self.folder
        if url.endswith("/rules"):
            rules = [dict(name=r["title"],state="inactive",health="ok") for r in self.rows.values()]
            return dict(data=dict(groups=[dict(name=group,rules=rules) for group in {r["ruleGroup"] for r in self.rows.values()}]))
        query = parse_qs(urlsplit(url).query)["query"][0]
        self.assertIn(query,[r[2] for r in a.RULES + a.K8S_RULES])
        return dict(data=dict(result=[dict(value=[0,v]) for v in self.values]))

    def run_check(self, install=True):
        with redirect_stdout(self.output):
            a.manage(self.api, install)

    def test_k8s_rules_are_separate_and_idempotent(self):
        self.run_check()
        with redirect_stdout(self.output):
            for install in [True, True, False]:
                a.manage(self.api, install, kubernetes=True)
        self.assertEqual(len(self.rows), 8)
        self.assertIn("3/3 OK", self.output.getvalue())
        for key, row in self.rows.items():
            if key.startswith("bond37-"):
                self.assertNotEqual(row["ruleGroup"], a.GROUP)
                self.assertNotIn("practice", row["data"][0]["model"]["expr"])
        self.assertIn("business_worker_recent_pong", self.rows["bond37-worker"]["data"][0]["model"]["expr"])

    def test_missing_folder_closed_and_old_name_supported(self):
        self.run_check()
        self.assertTrue(self.missing.closed)
        self.assertEqual(self.folder["title"], "Bond Operations")
        self.folder["title"] = "Bond Operations 35"
        self.run_check()
        self.assertEqual(len(self.rows), 5)

    def test_discord_recovery(self):
        firing, resolved = a.discord_template().split("range .Alerts.Resolved")
        self.assertIn(".Annotations.summary", firing)
        self.assertNotIn(".Annotations.summary", resolved)
        self.assertIn("NoData", resolved)
        self.assertIn("해제", resolved)

    def test_repeat(self):
        self.run_check()
        self.run_check()
        self.run_check(False)
        self.assertEqual(len(self.rows), 5)
        self.assertIn("5/5 OK", self.output.getvalue())

    def test_partial(self):
        self.run_check()
        self.rows.pop("bond35-wait")
        self.run_check()
        self.assertEqual(len(self.rows), 5)

    def test_foreign(self):
        self.run_check()
        self.rows["bond35-worker"]["notification_settings"]["receiver"]="other"
        with self.assertRaises(SystemExit):
            self.run_check()

    def test_contact(self):
        self.points = []
        with self.assertRaises(SystemExit):
            self.run_check()
        self.assertFalse(self.rows)

    def test_missing_metrics(self):
        self.values = []
        with self.assertRaises(SystemExit):
            self.run_check()
        self.assertFalse(self.rows)

    def test_read_only(self):
        with self.assertRaises(SystemExit):
            self.run_check(False)
        self.assertIsNone(self.folder)
