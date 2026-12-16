from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse


class ManualTests(TestCase):
    def setUp(self):
        self.worker = get_user_model().objects.create_user(username="new-staff")
        self.client.force_login(self.worker)
        self.url = reverse("manual")

    def test_permissions(self):
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.worker)
        self.assertEqual(guarded.post(self.url, {"question":"상담"}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_directory(self):
        result = self.client.get(self.url, {"guide":"M09"})
        self.assertContains(result, "상환기간 직접 확인")
        self.assertIn("no-store", result["Cache-Control"])

    @patch("customers.manual.call_ai")
    def test_forward_question_only(self, call):
        call.return_value = {"mode":"ai", "results":[{"id":"M03","text":"untrusted answer"}]}
        response = self.client.post(self.url, {"question":"부분이행","mode":"ai","loan_id":"1"})
        call.assert_called_once_with("/manual/search", {"question":"부분이행", "ai":True})
        self.assertContains(response, "Qwen 추천")
        self.assertContains(response, "실습 매뉴얼 M03")
        self.assertNotContains(response, "untrusted answer")

    @patch("customers.manual.call_ai")
    def test_filter(self, call):
        for value in ("010-1234-5678", "2026개회123", "a@test.invalid", " ", "a"*301):
            response = self.client.post(self.url, {"question":value})
            self.assertTrue(response.context["notice"])
            self.assertEqual(response.context["question"], "")
        call.assert_not_called()

    @patch("customers.manual.call_ai", side_effect=ConnectionRefusedError)
    def test_offline(self, call):
        response = self.client.post(self.url, {"question":"납입 약속"})
        self.assertContains(response, "검색 서버(8020)")
        self.assertContains(response, "?guide=M03")
