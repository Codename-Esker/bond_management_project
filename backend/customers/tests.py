from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .collections_rules import is_business_day, notice_for_days, overdue_status, payment_status
from .daily_recovery import daily_recovery
from .models import Loan


class OverdueTests(SimpleTestCase):
    def test_weekend_due_starts_monday_then_counts_calendar_days(self):
        due = date(2026, 12, 5)
        for offset, expected in [(0, 0), (1, 0), (2, 1), (8, 7)]:
            with self.subTest(offset=offset):
                self.assertEqual(overdue_status(due, due + timedelta(days=offset), 1)[0], expected)

    def test_holiday_followed_by_weekend(self):
        due = date(2026, 12, 25)
        self.assertEqual(overdue_status(due, date(2026, 12, 27), 1)[0], 0)
        self.assertEqual(overdue_status(due, date(2026, 12, 28), 1)[0], 1)

    def test_legal_review_still_uses_business_days(self):
        due = date(2026, 1, 5)
        days = [due + timedelta(days=i) for i in range(1, 120)]
        working = [day for day in days if is_business_day(day)]
        self.assertNotIn("법조치", overdue_status(due, working[58], 1)[1])
        self.assertIn("법조치", overdue_status(due, working[59], 1)[1])

    def test_pending_does_not_generate_notice(self):
        self.assertIsNone(notice_for_days(None))


class LoanWorkflowTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.worker = get_user_model().objects.create_user("worker")
        self.other = get_user_model().objects.create_user("other")
        call_command("demo_statement", stdout=StringIO())
        self.loan = Loan.objects.get(statement__account="DEMO-VA-001")
        self.loan.primary_owner = self.worker
        self.loan.save(update_fields=["primary_owner"])
        self.client.force_login(self.worker)

    def test_document_and_stage_boundaries(self):
        due = date(2026, 1, 5)
        statement = self.loan.statement
        statement.charges = [{"id": "fee", "due": due.isoformat(), "amount": 100000}]
        statement.save()
        url = reverse("notice_preview", args=[self.loan.pk])
        for days, title in [(6, None), (7, "독촉장"), (14, "독촉장"), (15, "내용증명"),
                            (20, "내용증명"), (21, "기한이익상실 통지서")]:
            with self.subTest(days=days), patch("django.utils.timezone.localdate", return_value=due + timedelta(days=days)):
                response = self.client.get(url)
                self.assertEqual(response.context["notice_title"], title)
                self.assertEqual(response.context["stage"], f"{title} 검토" if title else "초기 연체")

    def test_stale_statement(self):
        self.assertEqual(payment_status(self.loan, self.today + timedelta(days=1)), (None, "입금 확인 대기"))

    def test_partial_and_split_recovery(self):
        statement = self.loan.statement
        statement.deposits = []
        for index, amount in enumerate([40000, 60000]):
            statement.deposits.append({"id": str(index), "posted": self.today.isoformat(), "amount": amount})
            statement.save()
            report = daily_recovery(self.today, [])
            self.assertEqual(report["normalized"], index)
            self.assertEqual(len(report["records"]), index + 1)
            self.assertEqual(report["records"][0][-1], ["연체 잔여", "정상화"][index])
        self.assertEqual(report["total"], 100000)
        self.assertEqual(payment_status(self.loan, self.today)[0], 0)

    def test_reassignment_and_reimport(self):
        call_command("demo_statement", paid=True, stdout=StringIO())
        self.loan.primary_owner = self.other
        self.loan.save(update_fields=["primary_owner"])
        call_command("demo_statement", paid=True, stdout=StringIO())
        report = daily_recovery(self.today, [self.worker, self.other])
        self.assertEqual(report["bars"], [["worker", 100000], ["other", 0]])
        self.assertEqual(self.client.get(reverse("loan_detail", args=[self.loan.pk])).status_code, 404)

    def test_worker_cannot_assign(self):
        result = self.client.post(reverse("workspace"), {
            "action": "assign", "loans": [self.loan.pk], "new_primary": self.other.pk,
        })
        self.assertEqual(result.status_code, 403)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.primary_owner, self.worker)
