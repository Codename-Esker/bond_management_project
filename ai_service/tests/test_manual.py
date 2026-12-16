from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app.manual.service import GUIDES, search_manual
from app.model_loader import ModelError

client = TestClient(app)


class ManualSearchTests(TestCase):
    def test_questions(self):
        self.assertEqual(len({g["id"] for g in GUIDES}), len(GUIDES))
        for article in GUIDES:
            for q in (article["question"],article["title"]):
                self.assertEqual(search_manual(q)["results"][0]["id"], article["id"], q)

    @patch("app.manual.service.infer")
    def test_no_model_for_keywords(self, infer):
        self.assertEqual(search_manual("상환 기간 교체")["results"][0]["id"],"M09")
        infer.assert_not_called()

    @patch("app.manual.service.infer", return_value=("M04",1,True))
    def test_ai(self, infer):
        result = client.post("/manual/search",json={"question":"등록 당일 송금 순서를 어떻게 보나요?", "ai":True})
        self.assertEqual(result.json()["results"][0]["id"], "M04")
        self.assertEqual(result.json()["mode"], "ai")

    @patch("app.manual.service.infer")
    def test_invalid_response(self, infer):
        infer.return_value = ("임의 지침", 1, True)
        self.assertEqual(search_manual("없는 질문", True)["results"], [])
        infer.side_effect = ModelError("offline")
        self.assertEqual(search_manual("상담 등록", True)["mode"], "fallback")

    @patch("app.manual.service.infer")
    def test_no_private_numbers(self, infer):
        self.assertEqual(search_manual("010-1234-5678", True)["status"],"REDACT")
        infer.assert_not_called()
