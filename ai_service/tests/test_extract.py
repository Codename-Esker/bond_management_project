from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

client = TestClient(app)


def upload(content):
    return client.post("/document/extract", content=content)


class UploadTests(TestCase):
    def test_not_document(self):
        self.assertEqual(upload(b"invalid").status_code, 422)

    def test_size(self):
        with patch("app.main.MAX_BYTES", 5):
            self.assertEqual(upload(b"123456").status_code, 413)

    def test_corrupt_image(self):
        self.assertEqual(upload(b"\xff\xd8\xffbad").status_code, 422)

    @patch("app.document.extract.command", return_value="Pages: 21")
    def test_page_limit(self, command):
        self.assertEqual(upload(b"%PDF-").status_code, 422)
        command.assert_called_once()

    @patch("app.document.extract.command", side_effect=["Pages: 2", "변제계획서", "", ""])
    @patch("app.document.extract.ocr", return_value="월 변 제 금 300,000 원")
    def test_mixed_pdf(self, ocr, command):
        result = upload(b"%PDF-").json()
        self.assertEqual(result["methods"], ["PDF", "OCR"])
        self.assertEqual(result["text"], "변제계획서\n\n월 변제금 300,000 원")

    @patch("app.document.extract.ocr", return_value="변 제 계 획 서\n사 건 번 호 2026 개 회 00001")
    def test_photo(self, ocr):
        for fmt in ("JPEG", "PNG"):
            buf = BytesIO()
            Image.new("RGB", (24, 24)).save(buf, fmt)
            result = upload(buf.getvalue()).json()
            self.assertEqual(result["text"], "변제계획서\n사건번호 2026개회00001")
            self.assertFalse(ocr.call_args.args[0].exists())

    @patch("app.document.extract.command", side_effect=FileNotFoundError)
    def test_missing_tool(self, command):
        self.assertEqual(upload(b"%PDF-").status_code, 503)
