from unittest.mock import patch
from django.test import SimpleTestCase

from .tasks import compare_original, result_code


class DocumentStatusTests(SimpleTestCase):
    def check_response(self, data, status, code):
        with patch("customers.tasks.call_ai", side_effect=[{"text":"가상 문서"}, data]):
            actual, message = compare_original(b"sample")
        self.assertEqual(actual, status)
        self.assertEqual(result_code(actual, message), code)
        self.assertNotIn("PRIVATE", message)

    def test_document_review(self):
        for kind in ("UNSUPPORTED", "AMBIGUOUS"):
            with self.subTest(kind=kind):
                self.check_response({"status":kind, "message":"PRIVATE"}, "REVIEW", kind)

    def test_compare_error(self):
        self.check_response({"message":"PRIVATE"}, "FAILED", "AI_RESPONSE_ERROR")

    def test_incomplete_comparison(self):
        self.check_response({"rules":{}, "status":"INVALID_OUTPUT", "message":"PRIVATE"},
                            "REVIEW", "CHECK_ORIGINAL")
