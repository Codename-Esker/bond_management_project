from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout
from io import StringIO
import timing as t


class Timing(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "backup"
        self.group = dict(title=t.GROUP, folderUid=t.FOLDER, interval=60,
                          rules=deepcopy(list(t.SPECS.values())))
        self.state = "inactive"
        self.writes = 0

    def api(self, url, body=None, method=None):
        if url == t.ROUTE:
            if method == "PUT":
                self.group = deepcopy(body)
                self.writes += 1
            return deepcopy(self.group)
        rows = [dict(name=r["title"],state=self.state,health="ok") for r in self.group["rules"]]
        return dict(data=dict(groups=[dict(name=t.GROUP,rules=rows)]))

    def execute(self, action="alerts-fast"):
        with redirect_stdout(StringIO()):
            t.run(self.api, action, self.path)

    def test_restore(self):
        self.group["rules"][0]["notification_settings"]["repeat_interval"] = "4h"
        before = deepcopy(self.group)
        self.execute()
        self.assertEqual(self.group["interval"], 10)
        self.assertEqual(t.settings(self.group)["rows"]["bond35-worker"]["for"], "20s")
        for r in self.group["rules"]:
            self.assertEqual(r["notification_settings"]["group_interval"], "30s")
            self.assertEqual(r["notification_settings"]["group_wait"], "10s")
        self.execute()
        self.assertEqual(self.writes, 1)
        self.execute("alerts-restore")
        self.assertEqual(self.group, before)

    def test_no_extra(self):
        self.group["rules"].append(self.group["rules"][0])
        with self.assertRaises(SystemExit):
            self.execute()
        self.assertEqual(self.writes, 0)

    def test_active(self):
        self.state = "firing"
        with self.assertRaises(SystemExit):
            self.execute()
        self.assertEqual(self.writes, 0)

    def test_read_only(self):
        self.execute("alerts-timing")
        self.assertFalse(self.path.exists())
        self.assertEqual(self.writes, 0)
