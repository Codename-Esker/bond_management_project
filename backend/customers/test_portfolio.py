from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .models import Customer, Loan
from .tests import LoanTestCase


class PortfolioTests(LoanTestCase):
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

    def test_open_selection_preserves_order_and_rejects_hidden_loans(self):
        self.client.force_login(self.worker)
        second = Loan.objects.get(pk=self.loan.pk)
        second.pk = None
        second.save()
        url = reverse("loans_open")
        ids = [second.pk, self.loan.pk, second.pk]
        self.client.post(url, {"loans": ids})
        self.assertEqual(self.client.session["desk_loan_ids"], [self.loan.pk, second.pk])
        second.primary_owner = self.other
        second.save()
        self.assertContains(self.client.post(url, {"loans": ids}), "다시 선택해 주세요")

    def test_invalid_selection_never_partially_assigns(self):
        self.client.force_login(self.manager)
        for invalid in ("bad", "0", f"0{self.loan.pk}", str(2**63), "9" * 5000):
            with self.subTest(value=invalid[:20]):
                result = self.client.post(reverse("loans_assign"), {
                    "loans": [self.loan.pk, invalid], "new_primary": self.other.pk,
                })
                self.assertContains(result, "현재 조회 목록")
                self.loan.refresh_from_db()
                self.assertEqual(self.loan.primary_owner, self.worker)

    def test_assignment_checks_search_and_conflicts_for_entire_batch(self):
        self.client.force_login(self.manager)
        second = Loan.objects.get(pk=self.loan.pk)
        second.pk = None
        second.name = "별도 상품"
        second.secondary_owner = self.other
        second.save()
        payload = {"loans": [self.loan.pk, second.pk], "new_primary": self.other.pk}
        url = reverse("loans_assign")
        self.assertContains(self.client.post(url, dict(payload, product="실습")), "현재 조회 목록")
        self.assertContains(self.client.post(url, payload), "같은 직원")
        self.assertEqual(Loan.objects.filter(primary_owner=self.worker).count(), 2)

    def test_portfolio_query_count_does_not_grow_per_loan(self):
        self.client.force_login(self.manager)
        url = reverse("workspace")
        self.client.get(url)
        with CaptureQueriesContext(connection) as queries:
            self.client.get(url)
        second = Loan.objects.get(pk=self.loan.pk)
        second.pk = None
        second.secondary_owner = self.other
        second.save()
        with self.assertNumQueries(len(queries)):
            self.assertContains(self.client.get(url), "실습 채권")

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
