import json
import unittest

from run_qwen import EXPECTED, compare


class QwenOutputTests(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(compare(json.dumps(EXPECTED)), [])

    def test_invented_share(self):
        self.assertEqual(compare(json.dumps({**EXPECTED, "당사 배정액": 300000})), ["당사 배정액"])

    def test_invalid_amount_type(self):
        self.assertEqual(compare(json.dumps({**EXPECTED, "월 변제금": "300000"})), ["월 변제금"])

    def test_invalid_output(self):
        for text in ("{}", "[]", "설명"):
            with self.assertRaises(ValueError):
                compare(text)
