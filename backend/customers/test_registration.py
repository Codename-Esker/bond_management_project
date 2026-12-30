from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from django.core.files.uploadedfile import SimpleUploadedFile
from .case_summary import summarize
from .models import Customer, Loan


class RegistrationTests(TestCase):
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

    def setUp(self):
        self.client.force_login(self.worker)

    def upload(self, kind, text, previous="", data=None):
        url = reverse("case_upload", args=[self.loan.pk, kind])
        with patch("customers.adjustments.read_document", return_value=text):
            return self.client.post(url, {"scan": SimpleUploadedFile("demo.pdf", data or b"%PDF-" + text.encode()),
                                          "previous": previous}, follow=True)

    def test_inline(self):
        response = self.client.post(reverse("add_call", args=[self.loan.pk]), {
            "body": "내일 30만원 입금 약속", "receiver_token": self.client.get(
                reverse("loan_detail", args=[self.loan.pk])).context["receiver_token"],
            "promise_date": "2099-01-01", "promise_amount": 250000, "confirm_promise": "on",
        }, HTTP_X_CALL_FORM="1")
        self.assertContains(response, "250,000원")
        self.assertContains(response, "내일 30만원 입금 약속")
        self.assertContains(self.client.get(reverse("loan_detail", args=[self.loan.pk])), "2099.01.01")

    @patch("customers.adjustments.check_upload", return_value=(True, "Qwen 대조 일치"))
    def test_replace_and_keep_history(self, check):
        self.upload("rehab", "사건번호 2026개회1\n월 변제금 30,000원")
        case = self.loan.adjustments.get()
        old = case.scans.get()
        review = old.reviews.create(author=self.worker, state="approved", plan={"monthly": 30000})
        case.approved_review = review
        case.save()
        other = self.loan.adjustments.create(kind="bankruptcy")
        other.scans.create(filename="different.pdf", original=b"other")
        self.upload("rehab", "사건번호 2026개회1\n월 변제금 50,000원", old.pk)
        case.refresh_from_db()
        old.refresh_from_db()
        self.assertEqual(bytes(old.original), b"")
        self.assertEqual(case.approved_review, review)
        self.assertEqual(case.scans.exclude(original=b"").get().plan["monthly"], 50000)
        self.assertEqual(bytes(other.scans.get().original), b"other")
        self.assertEqual(self.client.get(reverse("case_scan", args=[self.loan.pk, old.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("plan_review", args=[self.loan.pk, old.pk]), {"action":"pending"}).status_code, 400)

    @patch("customers.adjustments.check_upload", return_value=(True, "Qwen 대조 일치"))
    def test_recovery(self, check):
        text = "접수번호 W-101\n월 상환액 55,000원\n상환기간 24개월"
        self.assertContains(self.upload("recovery", text), "55,000원")
        case = self.loan.adjustments.get()
        old = case.scans.get()
        self.assertEqual(case.reference, "W-101")
        for content in ("", "접수번호 W-102\n월 상환액 60,000원", "접수번호 W-101"):
            self.upload("recovery", content, old.pk)
            self.assertEqual(case.scans.get(), old)
        self.upload("recovery", text, old.pk)
        self.assertEqual(case.scans.get(), old)
        self.upload("recovery", text + " ", old.pk)
        self.assertNotEqual(case.scans.get(), old)
        self.upload("recovery", text, old.pk)
        self.assertEqual(case.scans.count(), 1)

    def test_conflict(self):
        with self.assertRaises(ValueError):
            summarize("파산선고 결정문\n사건번호 2026하단1", "rehab")
        _, plan, _ = summarize("사건번호 2026하단1\n선고일 2226.12.15\n법원명 서울회생법원", "bankruptcy")
        self.assertEqual(plan["summary"], {"법원명":"서울회생법원"})

    sample = "신용회복\n접수번호 001-123\n확정일 2026-12-01\n조정금액 6,000,000원\n월상환금 100,000원\n상환기간 60개월"

    def comparison(self):
        fields = {"접수번호": "001-123", "확정일": "2026-12-01", "조정금액": 6000000,
                  "월 상환금": 100000, "상환기간": "60개월", "최초 납입일": None}
        return {"rules": {"document_type": "신용회복", "fields": fields}, "ai": fields.copy()}

    @patch("customers.auto_compare.call_ai")
    def test_retry_and_duplicate(self, api):
        api.side_effect = TimeoutError
        self.assertContains(self.upload("recovery", self.sample), "인식 후보")
        case = self.loan.adjustments.get()
        self.assertFalse(case.reference)
        old = case.scans.get()
        api.side_effect = None
        api.return_value = self.comparison()
        self.assertContains(self.upload("recovery", self.sample, old.pk), "재비교 완료")
        case.refresh_from_db()
        self.assertEqual(case.reference, "001-123")
        self.assertEqual(case.scans.get(), old)
        self.assertContains(self.upload("recovery", self.sample, old.pk), "중복 저장하지")
        self.assertEqual(api.call_count, 2)

    @patch("customers.auto_compare.call_ai")
    def test_protect_original(self, api):
        api.return_value = self.comparison()
        self.upload("recovery", self.sample)
        case = self.loan.adjustments.get()
        old = case.scans.get()
        mismatch = self.comparison()
        mismatch["ai"]["조정금액"] = 123
        for bad in (mismatch, {}, {"message": "GPU 오류"}, {"status":"INVALID_OUTPUT"}):
            api.return_value = bad
            self.assertContains(self.upload("recovery", self.sample, old.pk, b"%PDF-x"), "기존 파일")
            self.assertEqual(case.scans.get(), old)
        api.side_effect = TimeoutError
        self.upload("recovery", self.sample, old.pk, b"%PDF-y")
        self.assertEqual(case.scans.get(), old)
        api.side_effect = None
        api.return_value = self.comparison()
        self.upload("recovery", self.sample, old.pk, b"%PDF-z")
        self.assertEqual(bytes(case.scans.get().original), b"%PDF-z")

    @patch("customers.auto_compare.call_ai")
    def test_reference_changed_during_analysis(self, api):
        case = self.loan.adjustments.create(kind="recovery", reference="001-123")
        def change(*args):
            case.reference = "002-123"
            case.save()
            return self.comparison()
        api.side_effect = change
        self.upload("recovery", self.sample)
        self.assertFalse(case.scans.exists())

    @patch("customers.recovery_ocr.read_original")
    @patch("customers.auto_compare.call_ai")
    def test_webp_retry(self, api, second):
        api.return_value = self.comparison()
        self.upload("recovery", self.sample)
        case = self.loan.adjustments.get()
        old = case.scans.get()
        incomplete = self.sample.replace("조정금액 6,000,000원", "")
        second.return_value = self.sample.replace("100,000원", "110,000원")
        self.assertContains(self.upload("recovery", incomplete, old.pk, b"RIFF1234WEBP"), "판독 결과가 다릅니다")
        self.assertEqual(case.scans.get(), old)
        second.return_value = self.sample
        self.assertContains(self.upload("recovery", incomplete, old.pk, b"RIFF1234WEBP"), "교체 완료")
        self.assertNotEqual(case.scans.get(), old)

    @patch("customers.recovery_ocr.read_korean_period", return_value="60개월")
    @patch("customers.recovery_ocr.read_original")
    @patch("customers.auto_compare.call_ai")
    def test_recover_period_only(self, api, retry, korean):
        api.return_value = self.comparison()
        self.upload("recovery", self.sample)
        case = self.loan.adjustments.get()
        old = case.scans.get()
        broken = self.sample.replace("60개월", "60개윌")
        retry.return_value = broken
        response = self.upload("recovery", broken, old.pk, b"RIFF1234WEBP")
        self.assertContains(response, "상환기간 한국어 재인식")
        self.assertNotEqual(case.scans.get(), old)
        self.assertEqual(case.scans.get().plan["summary"]["상환 기간"], "60개월")
        self.assertIn("상환기간 60개월", api.call_args.args[1]["text"])

    @patch("customers.recovery_ocr.read_korean_period", return_value="60개윌")
    def test_period_correction(self, korean):
        from .recovery_ocr import repair_period
        broken = self.sample.replace("60개월", "60개윌")
        for value, confirm in [("", False), ("60개월", False), ("60", True), ("0개월", True)]:
            with self.assertRaises(ValueError):
                repair_period(b"", broken, value, confirm)
        self.assertEqual(repair_period(b"", broken, "60개월", True), (self.sample, "담당자 입력"))
        with self.assertRaises(ValueError):
            repair_period(b"", self.sample, "61개월", True)
        with self.assertRaises(ValueError):
            repair_period(b"", self.sample + "\n상환기간 50개월")
