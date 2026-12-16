import json
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app.document.service import TYPES, analyze_document

client = TestClient(app)


class DocumentTypes(TestCase):
    def test_all_types(self):
        self.assertEqual(len(TYPES), 8)
        for kind, labels in TYPES.items():
            with self.subTest(kind=kind):
                if kind == "신용회복":
                    result = analyze_document("신용회복\n접수번호 001-234")
                    self.assertEqual(result["fields"]["접수번호"], "001-234")
                    self.assertEqual(tuple(result["fields"]), labels)
                    continue
                result = analyze_document(" ".join(kind) + "\n사 건 번 호 2026 개 회 001")
                self.assertEqual(result["document_type"], kind)
                self.assertEqual(result["fields"]["사건번호"], "2026개회001")
                self.assertEqual(tuple(result["fields"]), labels)

    @patch("app.document.compare.infer")
    def test_mixed_skips_gpu(self, infer):
        for text in ("변제계획서\n지급명령", "지급명령\n지급명령", "채권자 목록\n채권자명 A\n채권자명 B"):
            response = client.post("/document/compare", json={"text": text})
            self.assertEqual(response.json()["status"], "AMBIGUOUS")
        infer.assert_not_called()

    def test_no_guess(self):
        self.assertEqual(analyze_document("결정문\n참고 자료 지급명령")["status"], "UNSUPPORTED")

    def test_date(self):
        for raw, expected in [("2026년 2월 3일", "2026-02-03"), ("2026.02.30", None)]:
            values = analyze_document("개인회생 개시결정문\n개시결정일 "+raw)["fields"]
            self.assertEqual(values["개시결정일"], expected)

    def test_creditor(self):
        values = analyze_document("채권자 목록\n채권번호 003\n이자 0원")["fields"]
        self.assertEqual(values["채권번호"], "003")
        self.assertEqual(values["이자"], 0)

    @patch("app.document.compare.infer")
    def test_order(self, infer):
        fields = {"사건번호": "2026차전001", "법원명": "가상법원", "청구금액": 1250000,
                  "원금": 1200000, "이자": 50000}
        infer.return_value = json.dumps(fields), 1, True
        text = "지급명령\n사건번호 2026차전001\n법원명 가상법원\n청구금액 1,250,000원\n원금 1200000원\n이자 50000원"
        data = client.post("/document/compare", json={"text": text}).json()
        self.assertEqual(data["review"], [])
        self.assertIsNone(data["rules"]["amount_check"])
        self.assertNotIn("월 변제금", infer.call_args.args[0])
