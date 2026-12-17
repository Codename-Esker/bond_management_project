from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from redis import RedisError

from .models import Customer, Loan
from .tasks import compare_original


class BackgroundTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.worker = get_user_model().objects.create_user(username="staff32")
        customer = Customer.objects.create(member_number="TEST32", name="테스트",
                                           birth_prefix="000101", phone="01000000000")
        cls.loan = Loan.objects.create(
            customer=customer, primary_owner=cls.worker, name="테스트",
            principal=10, balance=10, payment_day=3, repayment="일시", installment=10,
            start_date=date(2026, 1, 1), due_date=date(2027, 1, 1))
        case = cls.loan.adjustments.create(kind="rehab", reference="TEST")
        cls.scan = case.scans.create(original=b"sample", filename="test.pdf")
        cls.url = reverse("background_scan", args=[cls.loan.pk, cls.scan.pk])

    def setUp(self):
        self.client.force_login(self.worker)

    def test_button(self):
        page = self.client.get(reverse("adjustment", args=[self.loan.pk, "rehab"]))
        self.assertContains(page, "원본 백그라운드 분석")
        self.assertContains(page, self.url)

    @patch("customers.background.current", return_value={"status":"QUEUED"})
    @patch("customers.background.transition", side_effect=[True, False])
    @patch("customers.background.compare_scan.apply_async")
    def test_enqueue_once(self, send, transition, current):
        for _ in range(2):
            result = self.client.post(self.url, {"action":"compare_original"})
            self.assertEqual(result.status_code, 202)
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["args"], (self.worker.pk, self.loan.pk, self.scan.pk))
        self.assertEqual(send.call_args.kwargs["task_id"], transition.call_args_list[0].args[1])

    def test_bad_request(self):
        self.assertEqual(self.client.post(self.url, {"action":"edit"}).status_code, 400)

    def test_assignment_removed(self):
        Loan.objects.filter(pk=self.loan.pk).update(primary_owner=None)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url).status_code, 404)

    def test_replaced(self):
        self.scan.original = b""
        self.scan.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    @patch("customers.background.current", side_effect=RedisError)
    def test_no_redis(self, current):
        self.assertEqual(self.client.get(self.url).status_code, 503)

    @patch("customers.tasks.call_ai")
    def test_summary_only(self, ai):
        fields = {"사건번호":"PRIVATE"}
        ai.side_effect = [{"text":"PRIVATE"}, {"rules":{"fields":fields}, "ai":fields}]
        status, message = compare_original(b"sample")
        self.assertEqual(status, "DONE")
        self.assertNotIn("PRIVATE", message)

    @patch("customers.tasks.call_ai")
    def test_review_required(self, ai):
        ai.side_effect = [{"text":"PRIVATE"}, {"rules":{"fields":{"사건번호":"PRIVATE"}}, "ai":{"사건번호":"OTHER"}}]
        status, message = compare_original(b"sample")
        self.assertEqual(status, "REVIEW")
        self.assertIn("사건번호", message)
        self.assertNotIn("PRIVATE", message)
