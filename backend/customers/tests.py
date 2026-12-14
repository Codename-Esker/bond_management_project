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
from .models import AccountStatement, CaseScan, Customer, Loan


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

    def test_case_reference_capture_and_scan(self):
        self.client.force_login(self.worker)
        args = [self.loan.pk, "bankruptcy"]
        target = reverse("adjustment", args=args)
        response = self.client.post(reverse("case_reference", args=args), {"reference": "2026-01"})
        self.assertRedirects(response, target)

        image = BytesIO()
        Image.new("RGB", (1, 1)).save(image, format="PNG")
        png = image.getvalue()
        for route, field in [("case_capture", "image"), ("case_upload", "scan")]:
            with self.subTest(route=route):
                response = self.client.post(
                    reverse(route, args=args), {field: SimpleUploadedFile("test.png", png)},
                )
                self.assertRedirects(response, target)
        capture = CaseScan.objects.get(case__loan=self.loan, is_capture=True)
        scan = CaseScan.objects.get(case__loan=self.loan, is_capture=False)
        self.assertEqual((capture.case_reference, bytes(scan.original)), ("2026-01", png))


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
