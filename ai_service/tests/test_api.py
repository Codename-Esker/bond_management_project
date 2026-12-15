from unittest import TestCase
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
sample = """변제계획서
사건번호 2026개회00001
월 변제금 300,000원
변제횟수 36회
총 변제예정액 10,800,000원"""


def analyze(text):
    return client.post("/document/analyze", json={"text": text}).json()


class DemoTests(TestCase):
    def test_home(self):
        self.assertIn("업무 지원 실습", client.get("/").text)
        self.assertFalse(client.get("/health").json()["model_loaded"])

    def test_plan(self):
        result = analyze(sample)
        self.assertEqual(result["amount_check"], "일치")
        self.assertEqual(result["missing"], ["당사 배정액"])
        self.assertEqual(result["fields"]["사건번호"], "2026개회00001")
        self.assertEqual(result["status"], "REVIEW_REQUIRED")

    def test_mismatch(self):
        self.assertEqual(analyze(sample.replace("36회", "35회"))["amount_check"], "불일치")

    def test_duplicates(self):
        self.assertIsNone(analyze(sample + "\n월 변제금 500원")["fields"]["월 변제금"])

    def test_period_is_not_count(self):
        self.assertEqual(analyze(sample.replace("변제횟수 36회", "변제기간 36개월"))["amount_check"], "확인 필요")

    def test_unknown(self):
        self.assertEqual(analyze("기타 서류")["status"], "UNSUPPORTED")

    def test_invalid_input(self):
        self.assertEqual(client.post("/document/analyze", json={"text": " "}).status_code, 422)

    def test_manual(self):
        result = client.post("/manual/search", json={"question": "입금 약속과 연체"}).json()
        self.assertIn("입금 확인", result["results"][0]["source"])

    def test_no_source(self):
        result = client.post("/manual/search", json={"question": "주차장 위치"}).json()
        self.assertEqual(result["status"], "NOT_FOUND")
