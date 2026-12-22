from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app import model_loader, inference_metrics
from run_qwen import SAMPLE


class InferenceMetricsTests(TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.enterContext(patch.dict(inference_metrics._totals, document=(0, 0.), manual=(0, 0.)))
        self.enterContext(patch.object(model_loader, "_loaded", (1, 2)))

    @patch("app.model_loader.generate", return_value=("{}", 1.25))
    def test_document(self, generate):
        self.client.post("/document/compare", json={"text":SAMPLE})
        self.client.post("/document/compare", json={"text":"PRIVATE"})
        generate.assert_called_once()
        text = self.client.get("/metrics").text
        self.assertIn('bond_qwen_inference_seconds_sum{kind="document"} 1.250000', text)
        self.assertIn('bond_qwen_inference_seconds_count{kind="manual"} 0', text)
        self.assertNotIn("PRIVATE", text)

    @patch("app.model_loader.generate", return_value=("M09", 0.1))
    def test_manual(self, generate):
        self.client.post("/manual/search", json={"question":"자료 확인", "ai":True})
        self.assertIn('bond_qwen_inference_seconds_count{kind="manual"} 1',
                      self.client.get("/metrics").text)
