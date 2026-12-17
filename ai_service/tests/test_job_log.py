from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app import model_loader

client = TestClient(app)


class JobLogTests(TestCase):
    def test_inference_id_and_time(self):
        key = "a" * 32
        with patch.object(model_loader, "_loaded", (None, None)), \
                patch.object(model_loader, "generate", return_value=("M09", 0.25)), \
                self.assertLogs("bond.ai") as logs:
            res = client.post("/manual/search", headers={"X-Job-ID": key},
                              json={"question":"PRIVATE_SAMPLE", "ai":True})
        self.assertEqual(res.json()["mode"], "ai")
        self.assertEqual(res.headers["X-Job-ID"], key)
        self.assertTrue(all(key in line for line in logs.output))
        self.assertIn("predict_start", str(logs.output))
        self.assertIn("inference_ms=250.0", str(logs.output))
        self.assertNotIn("PRIVATE_SAMPLE", str(logs.output))

    def test_bad_id_and_validation_failure(self):
        with self.assertLogs("bond.ai") as logs:
            res = client.post("/manual/search", headers={"X-Job-ID":"PRIVATE_SAMPLE"}, json={})
        self.assertEqual(res.status_code, 422)
        self.assertRegex(res.headers["X-Job-ID"], r"^[a-f0-9]{32}$")
        self.assertIn("ai_error", str(logs.output))
        self.assertNotIn("PRIVATE_SAMPLE", str(logs.output))

    def test_model_failure_falls_back(self):
        with patch.object(model_loader, "_loaded", None), \
                patch.object(model_loader, "load_model", side_effect=OSError("PRIVATE_SAMPLE")), \
                self.assertLogs("bond.ai") as logs:
            res = client.post("/manual/search", json={"question":"입금 확인", "ai":True})
        self.assertEqual(res.json()["mode"], "fallback")
        self.assertIn("predict_error", str(logs.output))
        self.assertIn("manual_fallback", str(logs.output))
        self.assertNotIn("PRIVATE_SAMPLE", str(logs.output))
