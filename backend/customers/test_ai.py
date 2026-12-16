from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Customer, Loan
from .plan_reader import extract_plan
from .plan_review import ReviewForm


class DocumentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.manager = users.create_user(username="manager", is_superuser=True)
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
        cls.case = cls.loan.adjustments.create(kind="rehab", reference="TEST")
        cls.scan = cls.case.scans.create(filename="sample.pdf", original=b"demo", case_reference="TEST")
        cls.url = reverse("analyze_scan", args=[cls.loan.pk, cls.scan.pk])
        cls.review = reverse("plan_review", args=[cls.loan.pk, cls.scan.pk])
        cls.data = dict(monthly=300000, months=36, count=36, total=10800000, checked="on",
                        company="가상금융", number="002", share_monthly=50000,
                        share_count=36, share_total=1800000)

    def setUp(self):
        self.client.force_login(self.worker)

    @patch("customers.ai_client.call_ai", return_value={"text": "문서"})
    def test_extract_and_compare(self, api):
        self.assertEqual(self.client.post(self.url, {"mode": "extract"}).json(), {"text": "문서"})
        api.assert_called_once_with("/document/extract", b"demo")
        self.client.post(self.url, dict(mode="ai", text="문서", company="가상금융", number="002"))
        api.assert_called_with("/document/allocation", dict(text="문서", company="가상금융", number="002", ai=True))
        self.assertFalse(self.scan.reviews.exists())

    @patch("customers.ai_client.call_ai")
    def test_restricted(self, api):
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.worker)
        self.assertEqual(guarded.post(self.url, {"mode": "extract"}).status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.url, {"mode": "extract"}).status_code, 404)
        self.scan.is_capture = True
        self.scan.save()
        self.client.force_login(self.manager)
        self.assertEqual(self.client.post(self.url, {"mode": "extract"}).status_code, 404)
        api.assert_not_called()

    def test_reassignment(self):
        def transfer(*args):
            Loan.objects.filter(pk=self.loan.pk).update(primary_owner=self.other)
            return {"text": "문서"}
        with patch("customers.ai_client.call_ai", side_effect=transfer):
            self.assertEqual(self.client.post(self.url, {"mode": "extract"}).status_code, 404)

    @patch("customers.ai_client.call_ai", side_effect=TimeoutError)
    def test_manual_approval_during_outage(self, api):
        self.assertEqual(self.client.post(self.url, {"mode": "extract"}).status_code, 503)
        for user, action in [(self.worker, "pending"), (self.manager, "approved")]:
            self.client.force_login(user)
            version = self.client.get(self.review).context["version"]
            response = self.client.post(self.review, dict(self.data, version=version, action=action))
            self.assertEqual(response.status_code, 302)
            self.case.refresh_from_db()
            self.assertEqual(bool(self.case.approved_review), action == "approved")
        plan = self.case.approved_review.plan
        self.assertEqual(plan["monthly"], 300000)
        self.assertEqual(plan["allocation"]["share_monthly"], 50000)
        self.assertEqual(plan["allocation"]["number"], "002")
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.balance, 100)

    def test_validation(self):
        for change in [dict(number=""), dict(share_total=11111111, comment="확인"), dict(share_total=1)]:
            self.assertFalse(ReviewForm(dict(self.data, **change)).is_valid())

    @patch("customers.plan_reader.read_pages", return_value="변제기간 36개월\n채권자명 가상금융\n월 변제금 50000원")
    def test_exclude_creditor_from_plan(self, reader):
        self.assertEqual(extract_plan(b"test", True)[0], {"months": 36})
