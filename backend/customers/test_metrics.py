from django.test import SimpleTestCase, override_settings


@override_settings(ALLOWED_HOSTS=["web"])
class MetricsTests(SimpleTestCase):
    def test_metrics_without_database(self):
        result = self.client.get("/metrics?note=PRIVATE", HTTP_HOST="web:8010")
        self.assertContains(result, "bond_process_cpu_seconds_total ")
        self.assertNotContains(result, "PRIVATE")
        self.assertIn("version=0.0.4", result["Content-Type"])

    def test_read_only(self):
        self.assertEqual(self.client.post("/metrics", HTTP_HOST="web").status_code, 405)
