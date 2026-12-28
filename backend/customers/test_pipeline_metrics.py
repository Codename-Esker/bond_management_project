from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase
from django.utils import timezone
from redis import RedisError

from .models import ScanJob


class PipelineTests(TestCase):
    @patch("customers.pipeline_metrics.queue.llen", return_value=4)
    @patch("customers.pipeline_metrics.queue.exists", return_value=1)
    def test_totals_and_privacy(self, exists, length):
        now = timezone.now()
        for i, state in enumerate(["DONE", "REVIEW", "FAILED", "QUEUED", "RUNNING"]):
            ScanJob.objects.create(job_id="PRIVATE"+str(i), user_id=1, loan_id=1, scan_id=1,
                created_at=now, status=state, result_code="PRIVATE",
                started_at=now + timedelta(seconds=1) if i in (0, 1, 4) else None,
                finished_at=now + timedelta(seconds=2) if i < 3 else None)
        with self.assertNumQueries(1):
            response = self.client.get("/pipeline-metrics?note=PRIVATE")
        length.assert_called_once_with("celery")
        self.assertNotContains(response, "PRIVATE")
        for item in ["bond_scan_requests_total 5", "bond_queue_depth 4",
                     "bond_scan_wait_seconds_sum 3.000000", "bond_scan_wait_seconds_count 3",
                     "bond_scan_total_seconds_count 3", "bond_scan_total_seconds_sum 6.000000"]:
            self.assertContains(response, item)
        for state in ["DONE", "REVIEW", "FAILED"]:
            self.assertContains(response, f'bond_scan_finished_total{{status="{state}"}} 1')

    @patch("customers.pipeline_metrics.queue.llen", side_effect=RedisError("PRIVATE"))
    def test_unavailable_queue(self, length):
        result = self.client.get("/pipeline-metrics")
        self.assertContains(result, "bond_queue_read_ok 0")
        self.assertNotContains(result, "bond_queue_depth")
        self.assertNotContains(result, "PRIVATE")

    @patch("customers.pipeline_metrics.job_totals", side_effect=DatabaseError("PRIVATE"))
    def test_db_error(self, query):
        self.assertNotContains(self.client.get("/pipeline-metrics"), "PRIVATE", status_code=503)

    def test_read_only(self):
        self.assertEqual(self.client.post("/pipeline-metrics").status_code, 405)

    @patch("customers.pipeline_metrics.queue.exists", return_value=1)
    @patch("customers.pipeline_metrics.queue.llen", return_value=0)
    def test_idle(self, length, exists):
        response = self.client.get("/pipeline-metrics")
        self.assertContains(response, "bond_worker_recent_pong 1")
        self.assertContains(response, "bond_scan_finished_5m 0")
        self.assertContains(response, "bond_scan_per_minute_5m 0.0")
        self.assertNotContains(response, "bond_scan_failure_percent_5m")

    @patch("customers.pipeline_metrics.queue.exists", return_value=0)
    @patch("customers.pipeline_metrics.queue.llen", return_value=2)
    def test_boundaries(self, length, exists):
        now = timezone.now()
        cases = [("QUEUED", 59), ("QUEUED", 60), ("QUEUED", 540),
                 ("RUNNING", 20), ("RUNNING", 600),
                 ("DONE", 20), ("REVIEW", 120), ("FAILED", 299),
                 ("FAILED", 300), ("DONE", 500)]
        for i, (status, age) in enumerate(cases):
            stamp = now - timedelta(seconds=age)
            ScanJob.objects.create(job_id=str(i), user_id=1, loan_id=2, scan_id=3,
                created_at=stamp, status=status,
                started_at=stamp if status != "QUEUED" else None,
                finished_at=stamp if status in ("DONE", "REVIEW", "FAILED") else None)
        with patch("customers.pipeline_metrics.timezone.now", return_value=now):
            with self.assertNumQueries(1):
                response = self.client.get("/pipeline-metrics")
        for line in ["bond_worker_recent_pong 0", "bond_scan_running 1",
                     "bond_scan_long_wait 1", "bond_scan_stale 2",
                     "bond_scan_finished_5m 3", "bond_scan_per_minute_5m 0.6",
                     "bond_scan_failure_percent_5m 33.333"]:
            self.assertContains(response, line)

    @patch("customers.pipeline_metrics.queue.exists", side_effect=RedisError)
    @patch("customers.pipeline_metrics.queue.llen", return_value=0)
    def test_missing_worker_data(self, length, exists):
        response = self.client.get("/pipeline-metrics")
        self.assertNotContains(response, "bond_worker_recent_pong")
        self.assertContains(response, "bond_queue_read_ok 1")

    @patch("config.worker_probe.Redis.from_url")
    @patch("config.worker_probe.app.control.inspect")
    def test_no_heartbeat_on_timeout(self, inspect, store):
        from config.worker_probe import check
        inspect.return_value.ping.return_value = None
        with self.assertRaises(SystemExit):
            check()
        store.assert_not_called()

    @patch.dict("os.environ", BOND_WORKER_ROLE="business")
    @patch("customers.pipeline_metrics.queue.llen", return_value=0)
    @patch("customers.pipeline_metrics.queue.exists")
    @patch("customers.pipeline_metrics.queue.get", return_value=None)
    def test_worker_roles_are_independent(self, get, exists, length):
        for business, practice in [(0, 1), (1, 0), (1, 1), (0, 0)]:
            keys = {"bond:monitor:worker:business:pong": business,
                    "bond:monitor:worker:practice:pong": practice}
            exists.side_effect = keys.__getitem__
            response = self.client.get("/pipeline-metrics")
            self.assertContains(response, f"bond_business_worker_recent_pong {business}")
            self.assertContains(response, f"bond_practice_worker_recent_pong {practice}")
            self.assertNotContains(response, "bond_worker_recent_pong")

    @patch.dict("os.environ", BOND_WORKER_ROLE="business")
    @patch("customers.pipeline_metrics.queue.llen", return_value=0)
    @patch("customers.pipeline_metrics.queue.exists", side_effect=[RedisError(), 1])
    def test_unreadable_business_pong_is_not_a_zero(self, exists, length):
        response = self.client.get("/pipeline-metrics")
        self.assertNotContains(response, "bond_business_worker_recent_pong")
        self.assertContains(response, "bond_practice_worker_recent_pong 1")

    @patch("config.worker_probe.gethostname", return_value="pod")
    @patch("config.worker_probe.Redis.from_url")
    @patch("config.worker_probe.app.control.inspect")
    def test_probe_only_writes_own_key(self, inspect, store, hostname):
        from config.worker_probe import check
        inspect.return_value.ping.return_value = {"bond@pod": {"ok": "pong"}}
        for role in ("business", "practice", "compose"):
            with patch.dict("os.environ", BOND_WORKER_ROLE=role):
                check()
            suffix = "" if role == "compose" else role + ":"
            store.return_value.set.assert_called_once_with(f"bond:monitor:worker:{suffix}pong", "1", ex=75)
            store.reset_mock()
        with patch.dict("os.environ", BOND_WORKER_ROLE="typo"), self.assertRaises(ValueError):
            check()

    @patch.dict("os.environ", BOND_WORKER_ROLE="business")
    @patch("customers.pipeline_metrics.queue.llen", return_value=0)
    @patch("customers.pipeline_metrics.queue.exists", side_effect=lambda key: key.endswith("practice:pong"))
    @patch("customers.pipeline_metrics.queue.get", return_value=b"bond@bond-pg-worker-abc-123")
    @patch("config.worker_probe.app.control.inspect")
    def test_legacy_requires_exact_live_worker(self, inspect, get, exists, length):
        node = "bond@bond-pg-worker-abc-123"
        for replies, expected in [({node: {"ok": "pong"}}, 1), (None, 0),
                                  ({"bond@bond-worker-abc-123": {"ok": "pong"}}, 0)]:
            inspect.return_value.ping.return_value = replies
            result = self.client.get("/pipeline-metrics")
            self.assertContains(result, f"bond_business_worker_recent_pong {expected}")
            self.assertContains(result, f"bond_business_worker_legacy {expected}")
            self.assertContains(result, "bond_practice_worker_recent_pong 1")
        inspect.assert_called_with(destination=[node], timeout=0.8)
        get.assert_called_with("bond:monitor:worker:business:legacy-node")

    @patch.dict("os.environ", BOND_WORKER_ROLE="business")
    @patch("customers.pipeline_metrics.queue.llen", return_value=0)
    @patch("customers.pipeline_metrics.queue.exists", return_value=0)
    @patch("customers.pipeline_metrics.queue.get", side_effect=RedisError())
    def test_legacy_lookup_error_is_missing(self, get, exists, length):
        result = self.client.get("/pipeline-metrics")
        self.assertNotContains(result, "bond_business_worker_recent_pong")
        self.assertNotContains(result, "bond_business_worker_legacy")
