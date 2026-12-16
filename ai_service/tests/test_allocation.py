import json
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
HEADER = "채권자 목록\n사건번호 2026개회00008\n채권번호 | 채권자명 | 원금 | 이자 | 월 변제금 | 변제횟수 | 총 배정액\n"
ROW = "002 | 가상금융 | 2,000,000원 | 50,000원 | 50,000원 | 36회 | 1,800,000원"
TEXT = HEADER + "001 | 가상금융캐피탈 | 12원 | 0원 | 1원 | 12회 | 12원\n" + ROW


def request(text=TEXT, company="가상 금융", number="", ai=False):
    return client.post("/document/allocation", json={
        "text": text, "company": company, "number": number, "ai": ai,
    }).json()


class AllocationTest(TestCase):
    def test_exact(self):
        data = request()
        self.assertEqual(data["fields"]["채권번호"], "002")
        self.assertEqual(data["fields"]["총 배정액"], 1800000)
        self.assertEqual(data["amount_check"], "일치")
        self.assertEqual(data["line"], 5)

    def test_ambiguous(self):
        text = TEXT + "\n" + ROW.replace("002", "003")
        self.assertNotIn("fields", request(text))
        self.assertEqual(request(text, number="003")["fields"]["채권번호"], "003")

    def test_mismatch(self):
        self.assertEqual(request(TEXT.replace("36회", "35회"))["amount_check"], "불일치")

    def test_missing_amount(self):
        data = request(TEXT.replace("1,800,000원", "-"))
        self.assertIsNone(data["fields"]["총 배정액"])
        self.assertEqual(data["amount_check"], "확인 필요")

    def test_blocks(self):
        data = request("변제계획서\n월 변제금 300000원\n채권자명 A\n채권번호 001\n원금 10원\n채권자명 가상금융\n채권번호 002\n이자 0원")
        self.assertIsNone(data["fields"]["월 변제금"])
        self.assertIsNone(data["fields"]["원금"])
        self.assertEqual(data["fields"]["이자"], 0)

    @patch("app.document.compare.infer")
    def test_stop_before_gpu(self, infer):
        for text in (TEXT+"\n"+ROW, TEXT+"\n지급명령", TEXT.replace(" | 36회", ""), TEXT.replace("002", "-")):
            self.assertNotIn("fields", request(text, ai=True))
        for number in ("2", "001"):
            self.assertNotIn("fields", request(number=number, ai=True))
        infer.assert_not_called()

    @patch("app.document.compare.infer")
    def test_scoped_prompt(self, infer):
        fields = request()["fields"]
        fields["총 배정액"] = 123
        infer.return_value = json.dumps(fields), 1, True
        data = request(ai=True)
        self.assertEqual(data["review"], ["총 배정액"])
        self.assertNotIn("가상금융캐피탈", infer.call_args.args[0])
        self.assertEqual(data["rules"]["fields"]["총 배정액"], 1800000)

    def test_spacing(self):
        data = request(TEXT.replace(" | ", "   "))
        self.assertEqual(data["fields"]["원금"], 2000000)
