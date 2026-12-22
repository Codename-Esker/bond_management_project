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
                raise HTTPError(url,404,"missing",{},None)
            return self.folder
        if url.endswith("/rules"):
            rules = [dict(name=r["title"],state="inactive",health="ok") for r in self.rows.values()]
            return dict(data=dict(groups=[dict(name=a.GROUP,rules=rules)]))
        query = parse_qs(urlsplit(url).query)["query"][0]
        self.assertIn(query,[r[2] for r in a.RULES])
        return dict(data=dict(result=[dict(value=[0,v]) for v in self.values]))

    def run_check(self, install=True):
        with redirect_stdout(self.output):
            a.manage(self.api, install)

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
