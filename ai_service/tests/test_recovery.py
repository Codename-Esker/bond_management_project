from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch

from PIL import Image
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
SAMPLE = """채무조정 확정통지서
접수번호 001-234
채무조정 확정일 2026년 12월 15일
조정금액 6,000,000원
월 납입액 100,000원
상환기간 60개월
첫 납입일 2027.01.02"""


class RecoveryTests(TestCase):
    @patch("app.document.compare.infer")
    def test_fields(self, infer):
        expected = {"접수번호":"001-234", "확정일":"2026-12-15", "조정금액":6000000,
                    "월 상환금":100000, "상환기간":"60개월", "최초 납입일":"2027-01-02",
                    "조정유형":None, "접수일":None}
        infer.return_value = json.dumps(expected), 1, False
        result = client.post("/document/compare", json={"text":SAMPLE}).json()
        self.assertEqual(result["rules"]["fields"], expected)
        self.assertEqual(result["ai"], expected)
        expected["월 상환금"] = 90000
        infer.return_value = json.dumps(expected), 1, True
        self.assertIn("월 상환금", client.post("/document/compare", json={"text":SAMPLE}).json()["review"])

    @patch("app.document.compare.infer")
    def test_ambiguous(self, infer):
        for extra in ("접수번호 002-345", "월 상환금 10원"):
            data = client.post("/document/compare", json={"text":SAMPLE+"\n"+extra}).json()
            self.assertEqual(data["status"], "AMBIGUOUS")
        infer.assert_not_called()

    @patch("app.document.extract.ocr", return_value=SAMPLE)
    def test_webp(self, ocr):
        stream = BytesIO()
        Image.new("RGB",(150,100),"white").save(stream,format="WEBP")
        result = client.post("/document/extract", content=stream.getvalue()).json()
        self.assertEqual(result["kind"], "webp")
        self.assertIn("001-234", result["text"])
        ocr.assert_called_once()

    def test_invalid_webp(self):
        result = client.post("/document/extract", content=b"RIFFxxxxWEBPcorrupt")
        self.assertEqual(result.status_code, 422)

    @patch("app.document.compare.infer")
    def test_months(self, infer):
        values = {"사건번호":"2026개회01","월 변제금":300000,"변제횟수":36,
                  "총 변제예정액":10800000,"변제기간":"36개월","당사 배정액":None}
        infer.return_value = json.dumps(values), 1, True
        text = "변제계획서\n사건번호 2026개회01\n월 변제금 300000원\n변제횟수 36회\n변제기간 36개월\n총 변제예정액 10800000원"
        result = client.post("/document/compare", json={"text":text}).json()
        self.assertEqual(result["rules"]["fields"], values)
        self.assertEqual(result["ai"], values)

    @patch("app.document.compare.infer")
    def test_equivalent_format(self, infer):
        result = {"접수번호":"001-234", "확정일":"2026.12.15", "조정금액":"6,000,000원",
                  "월상환금":"100000", "상환기간":"60 개월", "최초납입일":"2027-01-02"}
        infer.return_value = json.dumps(result), 1, True
        item = client.post("/document/compare", json={"text":SAMPLE}).json()
        self.assertEqual(item["rules"]["fields"], item["ai"])
        for change in [{"월 상환금":100000}, {"조정금액":"6000,000원"}, {"확정일":"2026-02-30"},
                       {"상환기간":60}, {"월상환금":True}]:
            infer.return_value = json.dumps({**result, **change}), 1, True
            self.assertEqual(client.post("/document/compare", json={"text":SAMPLE}).json()["status"], "INVALID_OUTPUT")
