from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app


class MetricsTests(TestCase):
    @patch("app.model_loader.load_model")
    def test_model_state(self, load):
        for loaded in (False, True):
            with patch("app.metrics.model_loaded", return_value=loaded):
                response = TestClient(app).get("/metrics?note=PRIVATE")
                self.assertEqual(response.status_code, 200)
                self.assertIn(f"bond_qwen_loaded {int(loaded)}\n", response.text)
                self.assertNotIn("PRIVATE", response.text)
        load.assert_not_called()

    def test_read_only(self):
        self.assertEqual(TestClient(app).post("/metrics").status_code, 405)
