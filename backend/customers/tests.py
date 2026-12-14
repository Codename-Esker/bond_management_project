from datetime import date
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from PIL import Image

from .collections_rules import overdue_charges, overdue_status
from .models import CaseScan, Customer, Loan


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
