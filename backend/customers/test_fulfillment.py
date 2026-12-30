from datetime import date, datetime, timedelta
from types import SimpleNamespace
import json

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Loan, Customer
from .promise_status import evaluate
from .statements import normalize, prepare_statement


class AllocationTests(SimpleTestCase):
    start = datetime.fromisoformat("2025-12-29T12:00:00+09:00")
    today = date(2026, 1, 1)

    def promise(self, pk=1, day=2):
        return SimpleNamespace(pk=pk, created_at=self.start + timedelta(minutes=pk),
                               promise_date=self.start.date() + timedelta(days=day), promise_amount=300000)

    def check(self, rows, entries=None, age=3):
        deposits = []
        for moment, amount in rows:
            row = {"posted": moment[:10], "amount": amount}
            if "T" in moment:
                row["posted_at"] = moment + "+09:00"
            deposits.append(row)
        statement = SimpleNamespace(deposits=deposits, checked_at=self.start + timedelta(days=age))
        return evaluate(entries or [self.promise()], statement, self.today)

    def test_wait_until_day_ends(self):
        self.assertEqual(self.check([], [self.promise(day=3)])[1]["state"], "약속대기")
        self.assertEqual(self.check([])[1]["state"], "미이행")

    def test_no_incomplete_default(self):
        self.assertEqual(self.check([], age=2)[1]["state"], "확인 필요")
        self.assertEqual(evaluate([self.promise()], None, self.today)[1]["state"], "확인 필요")

    def test_split_and_deadline(self):
        info = self.check([("2025-12-31", 200000), ("2025-12-30", 100000)])[1]
        self.assertEqual((info["state"], info["remaining"]), ("약속이행", 0))
        partial = self.check([("2025-12-31", 100000), ("2026-01-01", 200000)])[1]
        self.assertEqual((partial["state"], partial["remaining"]), ("부분이행", 200000))

    def test_same_day(self):
        for stamp, state in [("2025-12-29", "확인 필요"), ("2025-12-29T10:00:00", "미이행"),
                             ("2025-12-29T13:00:00", "약속이행"), ("2025-12-28", "미이행")]:
            self.assertEqual(self.check([(stamp, 300000)])[1]["state"], state)

    def test_never_reuse(self):
        info = self.check([("2025-12-31", 400000)], [self.promise(2), self.promise(1)])
        self.assertEqual((info[1]["paid"], info[2]["paid"]), (300000, 100000))

    def test_ambiguous_can_shift_later_payment(self):
        info = self.check([("2025-12-29", 300000), ("2025-12-30", 300000)],
                          [self.promise(1), self.promise(2)])
        self.assertEqual(info[1]["state"], "약속이행")
        self.assertEqual(info[2]["state"], "확인 필요")

    def test_expired_first(self):
        info = self.check([("2025-12-31", 300000)], [self.promise(1, 1), self.promise(2)])
        self.assertEqual((info[1]["state"], info[2]["state"]), ("미이행", "약속이행"))

    def test_stamp_validation(self):
        data = dict(account="a", checked_at="2025-12-30T12:00:00+09:00", complete=True,
                    charges=[dict(id="c", amount=1, due="2025-12-29")])
        for stamp in ["2025-12-29T09:00:00", "2025-12-30T13:00:00+09:00", "2025-12-28T10:00:00Z"]:
            data["deposits"] = [dict(id="p", posted="2025-12-29", amount=1, posted_at=stamp)]
            with self.assertRaises(ValueError):
                normalize(data)


class PromiseScreenTests(TestCase):
    def test_call_then_import(self):
        users = get_user_model().objects
        worker = users.create_user(username="worker")
        manager = users.create_user(username="manager", is_superuser=True)
        customer = Customer.objects.create(member_number="TEST-P", name="실습", birth_prefix="900101", phone="010-1111-2222")
        loan = Loan.objects.create(customer=customer, primary_owner=worker, name="실습",
            principal=500000, balance=500000, start_date=date(2025, 1, 1), due_date=date(2028, 1, 1),
            payment_day=1, repayment="분할", installment=300000)
        self.client.force_login(worker)
        today = timezone.localdate().isoformat()
        response = self.client.post(reverse("add_call", args=[loan.pk]), dict(body="오늘 30만원 입금 약속",
            receiver_token=self.client.get(reverse("loan_detail", args=[loan.pk])).context["receiver_token"],
            promise_date=today, promise_amount=300000, confirm_promise="on"), HTTP_X_CALL_FORM="1")
        self.assertContains(response, "약속대기")
        self.client.force_login(manager)
        url = reverse("bank_import", args=[loan.pk])
        now = timezone.now().isoformat()
        data = dict(loan_id=loan.pk, complete=True, account="TEST-P", checked_at=now,
                    charges=[dict(id="c", amount=300000, due=today)],
                    deposits=[dict(id="t", amount=300000, posted=today, posted_at=now)])
        preview = self.client.post(url, {"action":"preview", "statement":SimpleUploadedFile("p.json",json.dumps(data).encode())})
        self.assertContains(preview, "납입 약속 판정 미리보기")
        self.assertContains(preview, "약속이행")
        self.assertFalse(hasattr(loan, "statement"))
        self.client.post(url, {"action":"apply","token":preview.context["token"],"confirmed":"yes"})
        loan.refresh_from_db()
        self.assertEqual(loan.balance, 500000)
        self.client.force_login(worker)
        for name in ("loan_detail", "collection_log"):
            response = self.client.get(reverse(name, args=[loan.pk]))
            self.assertContains(response, "약속이행")
            self.assertContains(response, "기한 내 입금 300,000원")
        data["checked_at"] = timezone.now().isoformat()
        del data["deposits"][0]["posted_at"]
        updated, _ = prepare_statement(loan, data, loan.statement)
        self.assertEqual(updated.deposits[0]["posted_at"], loan.statement.deposits[0]["posted_at"])
