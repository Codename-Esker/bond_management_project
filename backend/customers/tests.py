import json
from datetime import date, timedelta
from io import BytesIO, StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .collections_rules import (
    is_business_day, notice_for_days, overdue_charges, overdue_status, payment_status,
)
from .daily_recovery import daily_recovery
from .models import AccountStatement, CaseScan, Customer, DemoCreditReport, Loan


class OverdueChargesTests(SimpleTestCase):
    def test_weekend_charge_enters_overdue_total_on_next_business_day(self):
        charges = [
            {"due": "2026-11-30", "amount": 100},
            {"due": "2026-12-12", "amount": 200},
        ]
        saturday_due = date(2026, 12, 12)
        sunday = date(2026, 12, 13)
        monday = date(2026, 12, 14)

        self.assertEqual(overdue_status(saturday_due, sunday, 200)[0], 0)
        self.assertEqual(overdue_charges(charges, sunday), 100)
        self.assertEqual(overdue_status(saturday_due, monday, 200)[0], 1)
        self.assertEqual(overdue_charges(charges, monday), 300)


class WorkEndpointTests(TestCase):
    def test_separate_contract_and_credit(self):
        self.client.force_login(self.worker)
        today = timezone.localdate()
        self.customer.scores.create(as_of=today - timedelta(days=30), nice=742, kcb=703)
        self.customer.scores.create(as_of=today, nice=728, kcb=694)
        report = DemoCreditReport.objects.create(customer=self.customer, as_of=today)
        report.debts.create(lender="타사A", product="할부", balance=800, overdue=30, overdue_since=today)
        report.debts.create(lender="타사A", product="카드", balance=100)
        inside = self.client.get(reverse("contract_detail", args=[self.loan.pk]))
        self.assertContains(inside, "728점")
        self.assertNotContains(inside, "타사A")
        self.assertFalse(self.customer.credit_accesses.exists())
        outside = self.client.get(reverse("credit_report", args=[self.loan.pk]))
        self.assertContains(outside, "타사A")
        self.assertNotContains(outside, "실습 채권")
        self.assertEqual(outside.context["cards"], [("NICE", 728, 742, -14), ("KCB", 694, 703, -9)])
        self.assertEqual((outside.context["total"], outside.context["late_amount"], outside.context["lenders"]), (900, 30, 1))
        self.assertEqual(self.customer.credit_accesses.get().user, self.worker)

    def test_report_access_and_other_contracts(self):
        self.client.force_login(self.worker)
        other = Loan.objects.get(pk=self.loan.pk)
        other.pk = None
        other.primary_owner = self.other
        other.name = "타인담당 대출"
        other.save()
        url = reverse("contract_detail", args=[self.loan.pk])
        self.assertNotContains(self.client.get(url), other.name)
        for route in ("contract_detail", "credit_report"):
            self.assertEqual(self.client.get(reverse(route, args=[other.pk])).status_code, 404)
        self.assertFalse(self.customer.credit_accesses.exists())
        other.secondary_owner = self.worker
        other.save()
        self.assertContains(self.client.get(url), other.name)

    def test_report_empty_and_prior(self):
        self.client.force_login(self.manager)
        url = reverse("credit_report", args=[self.loan.pk])
        self.assertContains(self.client.get(url), "보고서 미제공")
        today = timezone.localdate()
        report = DemoCreditReport.objects.create(customer=self.customer, as_of=today - timedelta(days=1))
        self.assertContains(self.client.get(url), "기준일 현재 타기관 대출이 없습니다")
        report.as_of = today
        report.save()
        report.debts.create(lender="외부", product="신용", balance=300)
        self.assertEqual(self.client.get(url).context["balance_change"], 300)
        self.client.force_login(self.worker)
        self.assertEqual(len(self.client.get(url).context["logs"]), 1)

    def test_repayment_allocation(self):
        self.client.force_login(self.worker)
        today = timezone.localdate()
        statement = AccountStatement.objects.create(
            loan=self.loan, account="TEST", checked_at=timezone.now(),
            charges=[{"id": str(i), "due": (today-timedelta(days=i)).isoformat(), "amount": 100} for i in (60, 30)],
            deposits=[{"id": str(i), "posted": today.isoformat(), "amount": i} for i in (70, 80)])
        url = reverse("contract_detail", args=[self.loan.pk])
        data = self.client.get(url).context
        self.assertEqual((data["overdue"], data["paid_count"], data["latest_amount"]), (50, 1, 150))
        self.assertEqual([r["paid"] for r in data["history"]], [50, 100])
        statement.checked_at -= timedelta(days=1)
        statement.save()
        self.assertIsNone(self.client.get(url).context["overdue"])

    def test_partial_payment_today_and_future_charge(self):
        from .reports import repayment_history

        today = timezone.localdate()
        statement = AccountStatement.objects.create(
            loan=self.loan, account="PARTIAL", checked_at=timezone.now(),
            charges=[
                {"id": str(i), "due": (today + timedelta(days=i)).isoformat(), "amount": 100}
                for i in (-10, 0, 1)
            ],
            deposits=[{"id": "a", "posted": today.isoformat(), "amount": 140}],
        )
        self.assertEqual(payment_status(self.loan, today), (0, "오늘 납입 예정"))
        history = repayment_history(self.loan, today)["history"]
        self.assertEqual([(r["id"], r["paid"]) for r in history], [("0", 40), ("-10", 100)])
        statement.deposits[0]["amount"] = 300
        self.assertEqual(payment_status(self.loan, today), (0, "미납 없음"))
        self.assertEqual(repayment_history(self.loan, today)["paid_count"], 2)

    def test_statement_optional_parts(self):
        from .statements import normalize
        row = {"id": "1", "due": "2026-01-01", "amount": 100, "principal": 90, "interest": 10}
        data = {"complete": True, "account": "test", "checked_at": timezone.now().isoformat(),
                "charges": [row], "deposits": []}
        self.assertEqual(normalize(data)[2]["charges"][0], row)
        row["interest"] = 15
        with self.assertRaises(ValueError):
            normalize(data)

    def test_demo_report_rerun(self):
        for _ in range(2):
            call_command("seed_report_demo", owner=self.worker.username, stdout=StringIO())
        self.client.force_login(self.worker)
        loan = Loan.objects.get(contract_number="DEMO-LN-01")
        data = self.client.get(reverse("contract_detail", args=[loan.pk])).context
        self.assertEqual(data["paid_count"], 16)
        self.assertEqual(data["balance_sum"], 20000000)
        self.assertEqual(loan.customer.scores.count(), 2)

    def bank_preview(self, data):
        return self.client.post(reverse("bank_import", args=[self.loan.pk]), {
            "action": "preview", "statement": SimpleUploadedFile("example.json", json.dumps(data).encode()),
        })

    def test_phone_handoff_and_bank_permissions(self):
        self.client.force_login(self.worker)
        detail = reverse("loan_detail", args=[self.loan.pk])
        url = reverse("bank_import", args=[self.loan.pk])
        response = self.client.get(detail)
        self.assertContains(response, "tel:01011112222")
        self.assertNotContains(response, url)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.bank_preview({}).status_code, 403)
        self.assertEqual(self.client.get(reverse("demo_file", args=[self.loan.pk])).status_code, 403)
        self.assertFalse(self.loan.calls.exists())
        self.customer.phone = "010-1234-1234;invalid"
        self.customer.save()
        self.assertNotContains(self.client.get(detail), "tel:010")
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(detail), url)
        self.assertEqual(self.client.get(reverse("demo_file", args=[self.loan.pk])).status_code, 404)

    def test_statement_preview_apply_and_replay(self):
        self.client.force_login(self.manager)
        today = timezone.localdate()
        url = reverse("bank_import", args=[self.loan.pk])
        data = {"complete": True, "checked_at": timezone.now().isoformat(), "account": "TEST-ACCOUNT",
                "charges": [{"amount": 10, "due": (today - timedelta(days=30)).isoformat(), "id": "due"}],
                "deposits": [{"amount": 10, "posted": today.isoformat(), "id": "paid"}]}
        self.assertContains(self.bank_preview(data), "loan_id")
        data["loan_id"] = self.loan.pk
        preview = self.bank_preview(data)
        self.assertEqual(preview.context["days"], 0)
        self.assertEqual(preview.context["amount"], 10)
        self.assertFalse(AccountStatement.objects.exists())
        payload = {"token": preview.context["token"], "action": "apply"}
        self.client.post(url, payload)
        payload["confirmed"] = "yes"
        self.client.post(url, dict(payload, token="tampered"))
        self.assertFalse(AccountStatement.objects.exists())
        self.assertRedirects(self.client.post(url, payload), url)
        self.client.post(url, payload)
        statement = AccountStatement.objects.get()
        self.assertEqual(len(statement.deposits), 1)
        self.assertEqual(statement.deposits[0]["owners"][0][0], self.worker.pk)
        self.assertEqual(daily_recovery(today, [self.worker])["total"], 10)
        self.assertContains(self.bank_preview(data), "이미 반영")
        changed = dict(data, checked_at=timezone.now().isoformat())
        self.assertContains(self.bank_preview(dict(changed, deposits=[])), "누락")
        self.assertContains(self.bank_preview(dict(changed, account="OTHER")), "연결 계좌")
        self.assertEqual(self.bank_preview(changed).context["amount"], 0)

    def test_bank_bad_files_and_stale_owner(self):
        self.client.force_login(self.manager)
        self.assertContains(self.bank_preview(["invalid"]), "loan_id")
        data = {"loan_id": self.loan.pk, "complete": True, "checked_at": timezone.now().isoformat(),
                "account": "USER", "charges": [{"amount": 5, "due": timezone.localdate().isoformat(), "id": "due"}],
                "deposits": []}
        self.assertContains(self.bank_preview(dict(data, complete=False)), "전체 대조")
        self.assertContains(self.bank_preview(dict(data, charges=data["charges"] * 2)), "중복")
        result = self.bank_preview(data)
        self.loan.primary_owner = self.other
        self.loan.save()
        self.client.post(reverse("bank_import", args=[self.loan.pk]), {
            "action": "apply", "confirmed": "yes", "token": result.context["token"],
        })
        self.assertFalse(AccountStatement.objects.exists())

    def test_demo_download_read_only(self):
        self.client.force_login(self.manager)
        call_command("demo_statement", stdout=StringIO())
        statement = AccountStatement.objects.get(account="DEMO-VA-001")
        url = reverse("demo_file", args=[statement.loan_id])
        data = self.client.get(url).json()
        self.assertEqual(data["deposits"][0]["amount"], 100000)
        statement.refresh_from_db()
        self.assertFalse(statement.deposits)
        call_command("demo_statement", paid=True, stdout=StringIO())
        self.assertEqual(len(self.client.get(url).json()["deposits"]), 1)

    def sample_plan(self):
        self.client.force_login(self.worker)
        case = self.loan.adjustments.create(kind="rehab", reference="TEST")
        scan = case.scans.create(filename="test.pdf", original=b"%PDF-demo", plan={"monthly": 101},
                                 status="인식", case_reference=case.reference)
        return scan, reverse("plan_review", args=[self.loan.pk, scan.pk])

    def plan_data(self, url, action="pending"):
        return {"version": self.client.get(url).context["version"], "monthly": 100, "months": 36,
                "count": 36, "total": 3600, "checked": "on", "action": action}

    def test_plan_approval_and_queue(self):
        scan, url = self.sample_plan()
        detail = reverse("loan_detail", args=[self.loan.pk])
        queue = reverse("review_queue")
        self.assertContains(self.client.get(reverse("adjustment", args=[self.loan.pk, "rehab"])), url)
        self.assertRedirects(self.client.post(url, self.plan_data(url)), url)
        self.assertIsNone(self.client.get(detail).context["latest_plan"])
        self.assertIsNone(self.client.get(reverse("workspace")).context["loans"][0].plan)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(queue), url)
        self.assertRedirects(self.client.post(url, self.plan_data(url, "approved")), url)
        self.assertNotContains(self.client.get(queue), url)
        self.assertEqual(self.client.get(detail).context["latest_plan"].plan["monthly"], 100)
        self.assertEqual(self.client.get(reverse("workspace")).context["loans"][0].plan["total"], 3600)
        scan.refresh_from_db()
        self.loan.refresh_from_db()
        self.assertEqual((scan.plan, bytes(scan.original), self.loan.balance), ({"monthly": 101}, b"%PDF-demo", 100))
        self.assertEqual(scan.reviews.count(), 2)

    def test_plan_permissions(self):
        scan, url = self.sample_plan()
        self.assertEqual(self.client.get(reverse("review_queue")).status_code, 403)
        for action in ("approved", "returned", "withdrawn"):
            self.assertEqual(self.client.post(url, self.plan_data(url, action)).status_code, 403)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)
        self.client.force_login(self.manager)
        scan.is_capture = True
        scan.save()
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse(scan.reviews.exists())

    def test_plan_mismatch_and_stale_request(self):
        scan, url = self.sample_plan()
        data = self.plan_data(url)
        for change in [{"total": 3700}, {"count": 0}, {"checked": ""}, {"monthly": ""}]:
            self.assertTrue(self.client.post(url, dict(data, **change)).context["form"].errors)
        self.assertFalse(scan.reviews.exists())
        self.client.post(url, dict(data, total=3700, comment="마지막 회차 금액 다름"))
        self.client.post(url, data)
        self.assertEqual(scan.reviews.count(), 1)
        self.assertEqual(scan.reviews.first().plan["total"], 3700)

    def test_plan_return_and_withdraw(self):
        scan, url = self.sample_plan()
        self.client.force_login(self.manager)
        self.client.post(url, self.plan_data(url, "approved"))
        scan.case.refresh_from_db()
        original = scan.case.approved_review_id
        self.assertIsNotNone(original)
        new = scan.case.scans.create(filename="next.pdf", original=b"%PDF-new")
        next_url = reverse("plan_review", args=[self.loan.pk, new.pk])
        self.client.force_login(self.worker)
        self.client.post(next_url, self.plan_data(next_url))
        self.client.force_login(self.manager)
        self.client.post(next_url, dict(self.plan_data(next_url, "returned"), comment="다시 대조"))
        scan.case.refresh_from_db()
        self.assertEqual(new.reviews.first().state, "returned")
        self.assertEqual(scan.case.approved_review_id, original)
        self.client.post(url, dict(self.plan_data(url, "withdrawn"), comment="잘못된 서류"))
        scan.case.refresh_from_db()
        self.assertIsNone(scan.case.approved_review_id)
        self.assertEqual(scan.reviews.count(), 2)

    def test_plan_reference_changed(self):
        scan, url = self.sample_plan()
        scan.case.reference = "다른 사건"
        scan.case.save()
        response = self.client.post(url, self.plan_data(url))
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(scan.reviews.exists())

    def test_plan_conflicting_values(self):
        from .plan_reader import extract_plan
        text = "월 변제금: 10,000원\n월 변제금: 20,000원\n변제기간 24개월\n총 변제금 금 240,000원"
        with patch("customers.plan_reader.read_pages", return_value=text):
            plan, status = extract_plan(b"test", False)
        self.assertEqual(plan, {"months": 24, "total": 240000})
        self.assertIn("월 변제금", status)

    def test_stats_manager_access(self):
        url = reverse("recovery_stats")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.worker)
        self.assertNotContains(self.client.get(reverse("workspace")), url)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("workspace")), url)
        self.assertContains(self.client.get(url), "선택한 조건에 해당하는 입금 기록이 없습니다")

    def test_stats_owner_history_and_period(self):
        self.client.force_login(self.manager)
        today = timezone.localdate()
        rows = []
        for index, (age, amount) in enumerate([(0, 15), (6, 25), (7, 10), (14, 50)]):
            rows.append({"posted": (today - timedelta(days=age)).isoformat(), "amount": amount,
                         "id": str(index), "owners": [[self.worker.pk, "worker"], [self.other.pk, "other"]]})
        rows.append({"posted": today.isoformat(), "amount": 5, "id": "legacy"})
        rows.append({"posted": today.isoformat(), "amount": 1, "id": "free",
                     "owners": [[None, "미배정"], [None, "미배정"]]})
        AccountStatement.objects.create(loan=self.loan, account="STAT", checked_at=timezone.now(), charges=[], deposits=rows)
        self.loan.primary_owner = self.other
        self.loan.save()
        url = reverse("recovery_stats")
        self.assertEqual(self.client.get(url).context["total"], 46)
        self.assertEqual(self.client.get(url, {"owner": "unknown"}).context["total"], 5)
        self.assertEqual(self.client.get(url, {"owner": "none"}).context["total"], 1)
        stats = self.client.get(url, {"owner": self.worker.pk}).context
        self.assertEqual((stats["total"], stats["principal"], stats["ratio"]), (40, 100, 40))
        self.assertEqual((stats["prior"], stats["change"]), (10, 30))
        self.assertEqual((len(stats["trend"]), stats["loan_count"], stats["page"].paginator.count), (7, 1, 2))
        self.assertEqual(self.client.get(url, {"owner": self.other.pk}).context["total"], 0)

    def test_stats_validation_and_monthly(self):
        self.client.force_login(self.manager)
        url = reverse("recovery_stats")
        today = timezone.localdate()
        for data in [{"start": today, "end": today - timedelta(days=1)}, {"end": today + timedelta(days=1)},
                     {"start": today - timedelta(days=366)}, {"owner": "invalid"}]:
            self.assertTrue(self.client.get(url, data).context["form"].errors)
        response = self.client.get(url, {"start": today - timedelta(days=60)})
        self.assertContains(response, "월별 회수 추이")
        self.assertIsNone(response.context["ratio"])

    def test_stats_pagination(self):
        self.client.force_login(self.manager)
        today = timezone.localdate().isoformat()
        rows = [{"posted": today, "amount": 2, "id": str(n)} for n in range(21)]
        AccountStatement.objects.create(loan=self.loan, account="STAT", checked_at=timezone.now(), charges=[], deposits=rows)
        response = self.client.get(reverse("recovery_stats"), {"page": 2, "owner": "unknown"})
        self.assertEqual(len(response.context["page"]), 1)
        self.assertEqual(response.context["total"], 42)
        self.assertContains(response, "owner=unknown")

    def test_legal_tabs_and_unassigned_access(self):
        self.client.force_login(self.worker)
        for kind in ("order", "suit", "execution", "attachment", "injunction"):
            url = reverse("legal_cases", args=[self.loan.pk, kind])
            self.assertContains(self.client.get(url), "새 사건 등록")
            self.assertEqual(self.client.post(url, {"note": "검토 시작", "status": "검토"}).status_code, 302)
        self.assertEqual(self.loan.legal_cases.count(), 5)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"note": "불가", "status": "검토"}).status_code, 404)

    def test_legal_history_and_closure(self):
        self.client.force_login(self.worker)
        url = reverse("legal_cases", args=[self.loan.pk, "order"])
        response = self.client.post(url, {"note": "준비 시작", "status": "준비", "next_date": timezone.localdate()})
        case = self.loan.legal_cases.get()
        detail = reverse("legal_detail", args=[self.loan.pk, "order", case.pk])
        self.assertRedirects(response, detail)
        version = self.client.get(detail).context["version"]
        self.loan.secondary_owner = self.other
        self.loan.save()
        self.client.force_login(self.other)
        data = {"court": "가상법원", "number": "TEST-1", "status": "종결", "note": "종결 확인",
                "next_date": timezone.localdate(), "version": version}
        self.assertRedirects(self.client.post(detail, data), detail)
        case.refresh_from_db()
        self.assertIsNone(case.next_date)
        self.assertEqual(case.events.first().author, self.other)
        self.assertContains(self.client.get(detail), "준비 시작")
        self.assertContains(self.client.get(detail), "준비 → 종결")
        self.client.post(detail, dict(data, note="오래된 화면"))
        self.assertEqual(case.events.count(), 2)
        self.assertEqual(self.client.get(reverse("legal_detail", args=[self.loan.pk, "suit", case.pk])).status_code, 404)

    def test_legal_validation(self):
        self.client.force_login(self.manager)
        url = reverse("legal_cases", args=[self.loan.pk, "suit"])
        data = {"court": "가상법원", "number": "TEST-2", "note": "접수 기록", "status": "접수"}
        self.client.post(url, data)
        for invalid in [data, dict(data, court=""), dict(data, number="2", filed_on=timezone.localdate()+timedelta(days=1))]:
            self.assertTrue(self.client.post(url, invalid).context["form"].errors)
        self.assertEqual(self.loan.legal_cases.count(), 1)

    def test_legal_delete_admin_only(self):
        self.client.force_login(self.worker)
        url = reverse("legal_cases", args=[self.loan.pk, "suit"])
        result = self.client.post(url, {"status": "준비", "note": "연습"})
        case = self.loan.legal_cases.get()
        delete = reverse("legal_delete", args=[self.loan.pk, "suit", case.pk])
        data = {"confirm": "yes", "version": case.updated_at.isoformat()}
        self.assertNotContains(self.client.get(result.url), delete)
        self.assertEqual(self.client.post(delete, data).status_code, 403)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(delete), "진행 이력 1건")
        self.assertEqual(self.client.post(delete, {"version": data["version"]}).status_code, 400)
        self.assertRedirects(self.client.post(delete, data), url)
        self.assertFalse(self.loan.legal_cases.exists())
        self.assertFalse(case.events.exists())

    def record_url(self, kind, item, action="edit"):
        return reverse("record_action", args=[self.loan.pk, kind, item.pk, action])

    def test_call_edit_preserves_metadata(self):
        self.client.force_login(self.worker)
        note = self.loan.calls.create(author=self.worker, agent="원상담자", receiver="010", body="원본")
        original = note.created_at
        self.loan.secondary_owner = self.other
        self.loan.save()
        self.client.force_login(self.other)
        url = self.record_url("call", note)
        self.assertContains(self.client.get(url), "원본")
        self.assertEqual(self.client.post(url, {"body": "수정", "agent": "변경", "receiver": "123"}).status_code, 302)
        note.refresh_from_db()
        self.assertEqual((note.body, note.agent, note.receiver, note.created_at), ("수정", "원상담자", "010", original))
        self.client.force_login(self.manager)
        delete = self.record_url("call", note, "delete")
        self.assertContains(self.client.get(delete), "삭제 확인")
        self.assertEqual(self.client.post(delete).status_code, 400)
        self.assertTrue(self.loan.calls.exists())
        self.client.post(delete, {"confirm": "yes"})
        self.assertFalse(self.loan.calls.exists())

    def test_worker_never_deletes(self):
        url, asset = self.make_asset("자동차담보대출")
        note = self.loan.calls.create(author=self.worker, agent="상담자", receiver="010", body="원본")
        price = asset.prices.create(source="엔카", day=timezone.localdate(), amount=30)
        lien = asset.liens.create(lender="기관", as_of=timezone.localdate(), source="확인", amount=10)
        for kind, item in [("asset", asset), ("call", note), ("registration", asset), ("price", price), ("lien", lien)]:
            delete = self.record_url(kind, item, "delete")
            self.assertEqual(self.client.get(delete).status_code, 403)
            self.assertEqual(self.client.post(delete, {"confirm": "yes"}).status_code, 403)
        for page, kind, item in [(url, "asset", asset), (reverse("loan_detail", args=[self.loan.pk]), "call", note)]:
            response = self.client.get(page)
            self.assertContains(response, self.record_url(kind, item))
            self.assertNotContains(response, self.record_url(kind, item, "delete"))
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.record_url("price", price), {"amount": 1}).status_code, 404)

    def test_vehicle_edit_and_admin_removal(self):
        url, asset = self.make_asset("차량담보대출")
        today = timezone.localdate()
        price = asset.prices.create(source="엔카", day=today, amount=30)
        lien = asset.liens.create(lender="기관", as_of=today, source="확인", amount=10)
        asset.registration, asset.extension = b"file", "pdf"
        asset.save()
        for kind, item, data in [
            ("asset", asset, {"identifier": "가상2", "description": "차종"}),
            ("price", price, {"source": "엔카", "day": today, "amount": 55}),
            ("lien", lien, {"lender": "수정기관", "amount": 11, "source": "확인", "as_of": today}),
        ]:
            edit = self.record_url(kind, item)
            self.assertContains(self.client.get(edit), "수정 저장")
            self.assertRedirects(self.client.post(edit, data), url)
        asset.refresh_from_db()
        self.assertEqual((asset.identifier, asset.prices.get().amount, asset.liens.get().lender), ("가상2", 55, "수정기관"))
        self.client.force_login(self.manager)
        for kind, item in [("registration", asset), ("price", price), ("lien", lien), ("asset", asset)]:
            delete = self.record_url(kind, item, "delete")
            self.assertContains(self.client.get(url), delete)
            self.assertContains(self.client.get(delete), "삭제 확인")
            self.assertEqual(self.client.post(delete, {"confirm": "yes"}).status_code, 302)
            if kind == "registration":
                asset.refresh_from_db()
                self.assertFalse(asset.registration)
                self.assertTrue(asset.prices.exists())
        self.assertFalse(self.loan.assets.exists())
        self.assertTrue(Loan.objects.filter(pk=self.loan.pk).exists())

    def test_property_edit_and_delete_confirmation(self):
        url, asset = self.make_asset("주택담보대출")
        asset.prices.create(source="KB시세", day=timezone.localdate(), amount=100)
        self.client.force_login(self.manager)
        self.assertRedirects(self.client.post(self.record_url("asset", asset), {
            "identifier": "새 주소", "description": "면적 수정",
        }), url)
        delete = self.record_url("asset", asset, "delete")
        self.assertContains(self.client.get(delete), "시세 1건")
        self.assertTrue(asset.prices.exists())
        self.client.post(delete, {"confirm": "yes"})
        self.assertFalse(asset.prices.exists())

    def test_call_snapshot_is_server_generated(self):
        self.client.force_login(self.worker)
        url = reverse("add_call", args=[self.loan.pk])
        with patch("customers.desk_tools.phone_line", return_value="02-000-0000"):
            self.client.post(url, {"body": "확인", "caller": "fake", "agent": "admin",
                                   "receiver": self.customer.phone})
        call = self.loan.calls.get()
        self.assertEqual((call.caller, call.receiver, call.agent), ("02-000-0000", self.customer.phone, "worker"))
        self.client.post(url, {"body": "새 상담", "receiver": "000"})
        self.assertEqual(self.loan.calls.count(), 1)
        self.assertContains(self.client.get(reverse("loan_detail", args=[self.loan.pk])), "02-000-0000")
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url, {"body": "차단"}).status_code, 404)

    def test_worker_receipts(self):
        self.client.force_login(self.worker)
        url = reverse("receipts", args=[self.loan.pk])
        today = timezone.localdate()
        self.assertContains(self.client.get(url), "오늘 확인된 입금이 없습니다")
        for index, owner in enumerate([self.worker, self.other, None]):
            loan = Loan.objects.get(pk=self.loan.pk)
            if index:
                loan.pk = None
                loan.primary_owner = owner
                loan.secondary_owner = self.worker if index == 2 else None
                loan.save()
            AccountStatement.objects.create(
                loan=loan, account=str(index), checked_at=timezone.now(), charges=[],
                deposits=[{"posted": today.isoformat(), "amount": value} for value in (10, 5)] +
                         [{"posted": (today - timedelta(days=1)).isoformat(), "amount": 90}],
            )
        context = self.client.get(url).context
        self.assertEqual(len(context["rows"]), 2)
        self.assertEqual((context["principal"], context["total"], context["count"], context["ratio"]), (200, 30, 4, 15))

    def make_asset(self, name):
        self.client.force_login(self.worker)
        self.loan.name = name
        self.loan.save()
        url = reverse("collateral", args=[self.loan.pk])
        self.assertContains(self.client.get(url), "등록")
        response = self.client.post(url, {"action": "add", "identifier": "가상", "description": "연습"})
        self.assertRedirects(response, response.url)
        return response.url, self.loan.assets.get()

    def test_import_listings(self):
        url, asset = self.make_asset("차량담보대출")
        payload = {"asset": asset.pk, "source": "엔카", "action": "listings", "listings": "A 1,000만원\nB 2000만 원"}
        self.assertContains(self.client.get(url), "붙여넣기")
        for _ in range(2):
            self.client.post(url, payload)
        self.assertEqual(asset.prices.count(), 2)
        self.assertEqual(self.client.get(url).context["stats"]["middle"], 15000000)

    def test_vehicle_quotes_and_lien(self):
        url, asset = self.make_asset("자동차담보대출")
        today = timezone.localdate()
        for src, amount, day in [("엔카", 10, today), ("케이카", 30, today), ("엔카", 80, today - timedelta(days=1))]:
            self.client.post(url, {"asset": asset.pk, "action": "price", "source": src, "day": day, "amount": amount})
        self.assertEqual(self.client.get(url).context["stats"]["middle"], 20)
        self.client.post(url, {"asset": asset.pk, "action": "lien", "lender": "기관", "source": "등록원부", "as_of": today, "amount": 50})
        self.assertContains(self.client.get(url), "등록원부")
        self.client.post(url, {"asset": asset.pk, "action": "scan", "scan": SimpleUploadedFile("test.pdf", b"%PDF-1.4 test")})
        download = reverse("registration", args=[self.loan.pk, asset.pk])
        self.assertEqual(self.client.get(download).content, b"%PDF-1.4 test")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(download).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_property_comparison(self):
        url, asset = self.make_asset("주택담보대출")
        for src, amount in [("KB시세", 100), ("실거래가", 115)]:
            self.client.post(url, {"asset": asset.pk, "action": "price", "source": src,
                                   "day": timezone.localdate(), "amount": amount})
        self.assertEqual(self.client.get(url).context["stats"]["gap"], 15)
        self.assertEqual(self.client.get(reverse("registration", args=[self.loan.pk, asset.pk])).status_code, 404)

    def test_apartment_api_filters_cancellations(self):
        url, asset = self.make_asset("주택담보대출")
        item = """<item><umdNm>가동</umdNm><aptNm>모의</aptNm><excluUseAr>84.8</excluUseAr>
        <dealAmount>50,000</dealAmount><dealYear>2025</dealYear><dealMonth>1</dealMonth><dealDay>3</dealDay></item>"""
        xml = "<response><resultCode>000</resultCode><totalCount>2</totalCount>" + item + item.replace(
            "<item>", "<item><cdealType>O</cdealType>") + "</response>"
        with patch.dict("os.environ", {"MOLIT_API_KEY": "test"}), patch("customers.apartment.urlopen") as fetch:
            fetch.return_value.__enter__.return_value.read.return_value = xml.encode()
            response = self.client.post(url, {"asset": asset.pk, "action": "lookup", "district": "11110",
                                              "month": "2025-01", "dong": "가동", "apartment": "모의", "area": "85"})
        self.assertEqual(response.context["market"]["middle"], 500000000)
        self.assertEqual(len(response.context["market"]["trades"]), 1)

    def test_credit_loan_has_no_collateral(self):
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(reverse("collateral", args=[self.loan.pk])).status_code, 404)

    def test_promise_is_not_a_payment(self):
        self.client.force_login(self.worker)
        url = reverse("collection_log", args=[self.loan.pk])
        self.assertContains(self.client.get(reverse("loan_detail", args=[self.loan.pk])), url)
        response = self.client.post(url, {
            "channel": "전화", "result": "납입 약속", "note": "분할 납입 예정",
            "promise_date": timezone.localdate(), "promise_amount": 50,
            "author": self.other.pk, "loan": 999,
        })
        self.assertRedirects(response, url)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.balance, 100)
        self.assertFalse(hasattr(self.loan, "statement"))
        self.assertEqual(self.loan.collection_entries.get().author, self.worker)
        self.assertContains(self.client.get(url, {"channel": "전화"}), "분할 납입 예정")
        self.assertNotContains(self.client.get(url, {"channel": "우편"}), "분할 납입 예정")

    def test_collection_log_access(self):
        url = reverse("collection_log", args=[self.loan.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        payload = {"channel": "방문", "result": "부재", "note": "방문 확인"}
        self.assertEqual(self.client.post(url, payload).status_code, 404)
        self.loan.secondary_owner = self.other
        self.loan.save()
        self.assertRedirects(self.client.post(url, payload), url)
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(url), "방문 확인")

    def test_invalid_collection_entries(self):
        self.client.force_login(self.worker)
        url = reverse("collection_log", args=[self.loan.pk])
        for fields in [
            {"result": "납입 약속"},
            {"result": "납입 약속", "promise_amount": 0, "promise_date": timezone.localdate()},
            {"result": "재연락 요청"},
            {"result": "부재", "follow_up": timezone.localdate() - timedelta(days=1)},
            {"result": "상담 완료", "promise_amount": 50},
        ]:
            response = self.client.post(url, {"channel": "전화", "note": "확인", **fields})
            self.assertTrue(response.context["form"].errors)
        self.assertFalse(self.loan.collection_entries.exists())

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

    def test_masked_rows_and_authorized_detail(self):
        self.client.force_login(self.worker)
        customer = Customer.objects.create(
            member_number="TEST-2", name="추가고객", birth_prefix="880917", phone="010-4567-8912",
        )
        second = Loan.objects.get(pk=self.loan.pk)
        second.pk = None
        second.customer = customer
        second.save()
        listing = self.client.get(reverse("workspace"))
        self.assertContains(listing, "88****-*******")
        self.assertNotContains(listing, customer.birth_prefix)
        result = self.client.post(reverse("loan_search", args=[self.loan.pk]),
                                  {"field": "name", "query": customer.name})
        self.assertContains(result, "***-****-8912")
        self.assertNotContains(result, customer.phone)
        self.assertNotContains(result, customer.birth_prefix)
        detail = self.client.get(reverse("loan_detail", args=[second.pk]))
        self.assertContains(detail, customer.phone)
        for response in (listing, result, detail):
            self.assertIn("no-store", response["Cache-Control"])

    def test_reassignment_revokes_open_session(self):
        self.client.force_login(self.worker)
        pk = self.loan.pk
        self.client.post(reverse("loans_open"), {"loans": [pk]})
        self.assertEqual(self.client.session["desk_loan_ids"], [pk])
        Loan.objects.filter(pk=pk).update(primary_owner=self.other)
        for route in ("loan_detail", "contract_detail", "credit_report", "notice_preview", "receipts"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route, args=[pk])).status_code, 404)
        edit = self.client.post(reverse("customer_edit", args=[pk]), {"phone": "01033334444"})
        self.assertEqual(edit.status_code, 404)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, "010-1111-2222")
        self.assertFalse(self.customer.credit_accesses.exists())

    def test_portfolio_search_open_and_assignment(self):
        self.client.force_login(self.worker)
        response = self.client.post(reverse("portfolio_search"), {"member": "TEST-1"})
        self.assertContains(response, "실습 채권")
        response = self.client.post(reverse("loans_open"), {"loans": [self.loan.pk]})
        self.assertRedirects(response, reverse("loan_detail", args=[self.loan.pk]))
        self.assertEqual(self.client.session["desk_loan_ids"], [self.loan.pk])

        payload = {"loans": [self.loan.pk], "new_primary": self.other.pk}
        self.assertEqual(self.client.post(reverse("loans_assign"), payload).status_code, 403)
        self.client.force_login(self.manager)
        self.assertRedirects(self.client.post(reverse("loans_assign"), payload), reverse("workspace"))
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.primary_owner, self.other)

    def test_secondary_access_and_unassignment(self):
        detail = reverse("loan_detail", args=[self.loan.pk])
        for owner, expected in [(self.other.pk, 200), ("none", 404)]:
            self.client.force_login(self.manager)
            result = self.client.post(reverse("loans_assign"), {
                "loans": [self.loan.pk], "new_secondary": owner,
            })
            self.assertRedirects(result, reverse("workspace"))
            self.loan.refresh_from_db()
            self.assertEqual(self.loan.primary_owner, self.worker)
            self.client.force_login(self.other)
            self.assertEqual(self.client.get(detail).status_code, expected)

    def test_customer_edit_and_detail_search(self):
        self.client.force_login(self.worker)
        edit_url = reverse("customer_edit", args=[self.loan.pk])
        self.assertEqual(self.client.get(edit_url).status_code, 405)
        response = self.client.post(edit_url, {"phone": "invalid"})
        self.assertEqual(response.context["action"], "edit")
        self.assertIn("phone", response.context["form"].errors)
        response = self.client.post(edit_url, {"phone": "01033334444"})
        self.assertRedirects(response, reverse("loan_detail", args=[self.loan.pk]))
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, "010-3333-4444")
        response = self.client.post(reverse("loan_search", args=[self.loan.pk]), {"field": "phone", "query": "3333"})
        self.assertEqual(list(response.context["results"]), [self.loan])

    @patch("customers.auto_compare.call_ai", side_effect=TimeoutError)
    def test_case_reference_capture_and_scan(self, offline):
        self.client.force_login(self.worker)
        args = [self.loan.pk, "bankruptcy"]
        target = reverse("adjustment", args=args)
        response = self.client.post(reverse("case_reference", args=args), {"reference": "2026-01"})
        self.assertRedirects(response, target)

        image = BytesIO()
        Image.new("RGB", (1, 1)).save(image, format="PNG")
        png = image.getvalue()
        self.assertContains(self.client.get(target), 'type="file"', count=1)
        self.client.post(reverse("case_capture", args=args), {"image": SimpleUploadedFile("old.png", png)})
        self.assertFalse(CaseScan.objects.filter(case__loan=self.loan).exists())
        with patch("customers.adjustments.read_document", return_value="사건번호 2026-01\n선고일 2026.12.15"):
            response = self.client.post(reverse("case_upload", args=args), {"scan": SimpleUploadedFile("test.png", png)})
        self.assertRedirects(response, target)
        scan = CaseScan.objects.get(case__loan=self.loan)
        self.assertEqual((scan.case_reference, bytes(scan.original)), ("2026-01", png))
        self.assertContains(self.client.get(target), "2026-12-15")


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

    def test_notice_excludes_weekend_installment_until_monday(self):
        statement = self.loan.statement
        statement.charges = [
            {"id": "old", "due": "2026-01-05", "amount": 100000},
            {"id": "sat", "due": "2026-01-17", "amount": 50000},
        ]
        statement.deposits = [{"id": "partial", "posted": "2026-01-16", "amount": 40000}]
        statement.save()
        for day, amount in [(18, 60000), (19, 110000)]:
            with self.subTest(day=day), patch("django.utils.timezone.localdate", return_value=date(2026, 1, day)):
                result = self.client.get(reverse("notice_preview", args=[self.loan.pk]))
                self.assertEqual(result.context["notice_title"], "독촉장")
                self.assertEqual(result.context["overdue_amount"], amount)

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
        result = self.client.post(reverse("loans_assign"), {
            "loans": [self.loan.pk], "new_primary": self.other.pk,
        })
        self.assertEqual(result.status_code, 403)
        self.loan.refresh_from_db()
        self.assertEqual(self.loan.primary_owner, self.worker)
