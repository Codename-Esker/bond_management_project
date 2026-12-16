import json
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import model_loader
from app.main import app
from run_qwen import SAMPLE, EXPECTED

client = TestClient(app)


def request(text=SAMPLE):
    return client.post("/document/compare", json={"text": text})


class CompareTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(model_loader, "_loaded", None))
        self.loader = self.enterContext(patch.object(model_loader, "load_model", return_value=(1, 2)))
        self.generate = self.enterContext(patch.object(model_loader, "generate",
                                          return_value=(json.dumps(EXPECTED), 1.5)))

    def test_reuse(self):
        first = request().json()
        self.assertFalse(first["reused"])
        self.assertEqual(first["review"], ["당사 배정액"])
        self.assertTrue(request().json()["reused"])
        self.loader.assert_called_once()
        self.assertTrue(client.get("/health").json()["model_loaded"])

    def test_conflict(self):
        self.generate.return_value = json.dumps({**EXPECTED, "당사 배정액": 123}), 2
        data = request().json()
        self.assertIn("당사 배정액", data["review"])
        self.assertIsNone(data["rules"]["fields"]["당사 배정액"])

    def test_bad_output(self):
        for answer in ("{}", '{"a":1,"a":2}', json.dumps({**EXPECTED, "변제횟수": True})):
            self.generate.return_value = answer, 2
            data = request().json()
            self.assertEqual(data["status"], "INVALID_OUTPUT")
            self.assertEqual(data["rules"]["amount_check"], "일치")

    def test_missing_model(self):
        self.loader.side_effect = OSError()
        self.assertEqual(request().status_code, 503)
        self.assertFalse(model_loader.model_loaded())
        self.assertEqual(client.post("/document/analyze", json={"text": SAMPLE}).status_code, 200)

    def test_invalid_input(self):
        self.assertEqual(request("a"*4001).status_code, 422)
        self.assertEqual(request("  ").status_code, 422)
        self.assertEqual(request("기타").json()["status"], "UNSUPPORTED")
        self.loader.assert_not_called()
