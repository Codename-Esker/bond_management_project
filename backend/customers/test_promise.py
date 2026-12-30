from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Customer, Loan


class PromiseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.worker = users.create_user(username="worker")
        cls.other = users.create_user(username="other")
        cls.customer = Customer.objects.create(
            member_number="TEST-1", name="테스트", birth_prefix="900101", phone="010-1111-2222",
        )
        cls.loan = Loan.objects.create(
            customer=cls.customer, primary_owner=cls.worker, name="실습 채권",
            principal=100, balance=100, start_date=date(2026, 1, 1), due_date=date(2027, 1, 1),
            payment_day=1, repayment="분할", installment=10,
        )
        cls.url = reverse("add_call", args=[cls.loan.pk])
        cls.data = dict(body="내일 30만원 입금 약속",
                        promise_date="2099-12-31", promise_amount="300000", confirm_promise="on")

    def setUp(self):
        self.client.force_login(self.worker)
        detail = self.client.get(reverse("loan_detail", args=[self.loan.pk]))
        self.data = dict(self.data, receiver_token=detail.context["receiver_token"])

    def test_confirmation_required(self):
        self.client.post(self.url, dict(self.data, confirm_promise=""))
        self.assertEqual(self.loan.calls.count(), 1)
        self.assertFalse(self.loan.collection_entries.exists())

    def test_confirmed_correction(self):
        self.client.post(self.url, dict(self.data, promise_amount="250000"))
        entry = self.loan.collection_entries.get()
        self.assertEqual(entry.promise_amount, 250000)
        self.assertEqual(entry.promise_date, date(2099, 12, 31))
        self.assertEqual((entry.author, entry.result, entry.channel), (self.worker, "납입 약속", "전화"))
        self.assertEqual(self.loan.calls.get().body, self.data["body"])
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.balance, 100)

    def test_invalid_retry(self):
        for change in [dict(promise_date="2000-01-01"), dict(promise_amount="0"), dict(promise_date="")]:
            response = self.client.post(self.url, dict(self.data, **change))
            self.assertContains(response, self.data["body"])
        self.assertFalse(self.loan.calls.exists())
        self.assertFalse(self.loan.collection_entries.exists())

    def test_access_and_receiver(self):
        self.client.post(self.url, dict(self.data, receiver_token="000"))
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 404)
        self.assertFalse(self.loan.collection_entries.exists())

    @patch("customers.models.CollectionEntry.save", side_effect=RuntimeError)
    def test_rollback(self, save):
        with self.assertRaises(RuntimeError):
            self.client.post(self.url, self.data)
        self.assertFalse(self.loan.calls.exists())
