from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .job_log import job_id
from .serializers import ScanAnalysisSerializer


class JobLogTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="demo-log")
        self.client.force_login(user)

    @patch("customers.ai_client.HTTPConnection")
    def test_id_forwarded_without_content(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"mode":"keyword","results":[{"id":"M03"}]}'
        with self.assertLogs("bond.web") as logs:
            res = self.client.post(reverse("manual"), {"question": "PRIVATE_SAMPLE"})
        key = res["X-Job-ID"]
        headers = connection.return_value.request.call_args.args[3]
        self.assertEqual(headers["X-Job-ID"], key)
        self.assertRegex(key, r"^[a-f0-9]{32}$")
        self.assertTrue(all(key in line for line in logs.output))
        self.assertNotIn("PRIVATE_SAMPLE", str(logs.output))
        self.assertIsNone(job_id.get())

    @patch("customers.manual.call_ai")
    def test_invalid_mode(self, call):
        with self.assertLogs("bond.web") as logs:
            self.client.post(reverse("manual"), {"question":"상담", "mode":"bad"})
        self.assertIn("manual_rejected", str(logs.output))
        call.assert_not_called()

    def test_analysis_limits(self):
        for data in [{"mode":"ai", "text":"가"*4001}, {"mode":"rules", "text":"문서", "number":"2"},
                     {"mode":"unknown"}, {"mode":"rules", "text":" "}]:
            self.assertFalse(ScanAnalysisSerializer(data=data).is_valid())
        serializer = ScanAnalysisSerializer(data={"mode":"extract", "force":"on"})
        self.assertTrue(serializer.is_valid())
        self.assertTrue(serializer.validated_data["force"])

    @patch("customers.ai_client.HTTPConnection")
    def test_unavailable(self, connection):
        connection.return_value.request.side_effect = TimeoutError("PRIVATE_SAMPLE")
        with self.assertLogs("bond.web") as logs:
            res = self.client.post(reverse("manual"), {"question":"상담"})
        self.assertContains(res, "검색 서버")
        self.assertIn("ai_failure", str(logs.output))
        self.assertNotIn("PRIVATE_SAMPLE", str(logs.output))
