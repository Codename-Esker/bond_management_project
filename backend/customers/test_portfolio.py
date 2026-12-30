from unittest.mock import patch

from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from .models import AccountStatement, Customer, Loan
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
        self.assertNotContains(detail, customer.phone)
        self.assertContains(detail, "010-****-8912")
        revealed = self.client.post(reverse("customer_value", args=[second.pk]), {"field": "phone"})
        self.assertEqual(revealed.json(), {"value": customer.phone})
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


class CustomerPrivacyTests(LoanTestCase):
    def setUp(self):
        self.client.force_login(self.worker)
        self.customer.address = "서울특별시 강남구 가상길 123"
        self.customer.work_address = "경기도 수원시 영통구 가상빌딩 502호"
        self.customer.work_phone = "031-123-4567"
        self.customer.account_number = "123-456-7890"
        self.customer.company = "가상직장"
        self.customer.bank_name = "가상은행"
        self.customer.save()

    def url(self, name):
        return reverse(name, args=[self.loan.pk])

    def detail(self):
        return self.client.get(self.url("loan_detail"))

    def reveal(self, field="phone"):
        return self.client.post(self.url("customer_value"), {"field": field})

    def test_masked_detail(self):
        response = self.detail()
        for text in ("010-****-2222", "031-***-4567", "서울특별시 강남구 ****", "경기도 수원시 영통구 ****",
                     "****-****-7890", self.customer.company, self.customer.bank_name):
            self.assertContains(response, text)
        self.assertContains(response, 'class="reveal"', count=5)

    def test_no_original_in_initial_response(self):
        response = self.detail()
        for text in (self.customer.phone, self.customer.work_phone, self.customer.account_number,
                     "가상길", "가상빌딩", 'name="receiver"', 'name="phone"', 'name="account_number"'):
            self.assertNotContains(response, text)

    def test_no_initial_dial_link(self):
        response = self.detail()
        self.assertNotContains(response, "tel:")
        self.assertNotContains(response, self.customer.phone.replace("-", ""))

    def test_manager(self):
        self.client.force_login(self.manager)
        self.assertEqual(self.reveal().json(), {"value": self.customer.phone})

    def test_primary_single_field(self):
        for field in ("phone", "address", "work_phone", "work_address", "account_number"):
            self.assertEqual(self.reveal(field).json(), {"value": getattr(self.customer, field)})

    def test_secondary(self):
        self.loan.secondary_owner = self.other
        self.loan.save()
        self.client.force_login(self.other)
        self.assertEqual(self.reveal().json(), {"value": self.customer.phone})
        self.assertContains(self.client.post(self.url("customer_form")), self.customer.phone)

    def test_unassigned(self):
        self.client.force_login(self.other)
        self.assertEqual(self.reveal().status_code, 404)
        self.assertEqual(self.client.post(self.url("customer_dial")).status_code, 404)

    def test_login_required(self):
        self.client.logout()
        for name in ("customer_value", "customer_form", "customer_edit", "customer_dial"):
            response = self.client.post(self.url(name), {"field": "phone"})
            self.assertEqual(response.status_code, 302)
            self.assertNotIn(self.customer.phone, response.url)

    def test_revoke_after_open(self):
        self.assertEqual(self.reveal().status_code, 200)
        self.assertContains(self.client.post(self.url("customer_form")), self.customer.address)
        self.loan.primary_owner = self.other
        self.loan.save()
        for name in ("customer_value", "customer_form", "customer_edit", "customer_dial"):
            result = self.client.post(self.url(name), {"field": "phone", "phone": "01033334444"})
            self.assertEqual(result.status_code, 404)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, "010-1111-2222")

    def test_allowlist(self):
        for field in ("name", "birth_prefix", "__dict__", "", ["phone", "address"]):
            self.assertEqual(self.reveal(field).status_code, 400)

    def test_post_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.worker)
        for name in ("customer_value", "customer_form", "customer_edit", "customer_dial"):
            self.assertEqual(client.get(self.url(name)).status_code, 405)
            self.assertEqual(client.post(self.url(name)).status_code, 403)

    def test_edit_form_permission(self):
        url = self.url("customer_form")
        response = self.client.post(url)
        self.assertContains(response, self.customer.account_number)
        self.assertNotContains(response, 'name="birth_prefix"')
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_stars_in_company_and_bank(self):
        data = {"company": "가상*직장", "bank_name": "가상*은행"}
        response = self.client.post(self.url("customer_edit"), data)
        self.assertEqual(response.status_code, 302)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.company, data["company"])
        self.assertEqual(self.customer.bank_name, data["bank_name"])

    def test_partial_edit_preserves_legacy_values(self):
        self.customer.phone = "010-****-2222"
        self.customer.account_number = "구계좌"
        self.customer.work_address = "기존 주소 ****"
        self.customer.save()
        response = self.client.post(self.url("customer_edit"), {"company": "새직장"})
        self.assertEqual(response.status_code, 302)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.company, "새직장")
        self.assertEqual(self.customer.phone, "010-****-2222")
        self.assertEqual(self.customer.account_number, "구계좌")
        self.assertEqual(self.customer.work_address, "기존 주소 ****")

    def test_partial_edit_without_existing_phone(self):
        self.customer.phone = ""
        self.customer.save()
        response = self.client.post(self.url("customer_edit"), {"bank_name": "새은행"})
        self.assertEqual(response.status_code, 302)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.phone, "")
        self.assertEqual(self.customer.bank_name, "새은행")

    def test_changed_numbers_still_validated(self):
        for field, value in (("phone", ""), ("phone", "02-123"), ("account_number", "123--4")):
            with self.subTest(field=field, value=value):
                response = self.client.post(self.url("customer_edit"), {field: value})
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)

    def test_masked_values_rejected(self):
        for field, value in (("phone", "010-****-2222"), ("address", "서울특별시 강남구 ****"),
                             ("work_address", "****"), ("work_phone", "031-***-4567"),
                             ("account_number", "****-****-7890")):
            old = getattr(self.customer, field)
            response = self.client.post(self.url("customer_edit"), {field: value})
            self.assertIn(field, response.context["form"].errors)
            self.customer.refresh_from_db()
            self.assertEqual(getattr(self.customer, field), old)

    def test_edit_preserves_other_fields(self):
        response = self.client.post(self.url("customer_edit"), {"company": "변경직장", "name": "무시"},
                                    HTTP_X_CUSTOMER_FORM="1")
        self.assertEqual(response.status_code, 204)
        updated = Customer.objects.get(pk=self.customer.pk)
        self.assertEqual(updated.company, "변경직장")
        for key in ("phone", "address", "work_address", "work_phone", "account_number", "bank_name", "name"):
            self.assertEqual(getattr(updated, key), getattr(self.customer, key))
        self.assertNotContains(self.detail(), updated.account_number)

    def test_changed_receiver(self):
        token = self.detail().context["receiver_token"]
        self.customer.phone = "010-3333-4444"
        self.customer.save()
        self.client.post(self.url("add_call"), {"body": "상담", "receiver_token": token})
        self.assertFalse(self.loan.calls.exists())

    def test_token_bound_to_user(self):
        token = self.detail().context["receiver_token"]
        self.client.force_login(self.manager)
        for data in ({"receiver_token": token}, {"receiver": self.customer.phone}):
            self.client.post(self.url("add_call"), {"body": "상담", **data})
        self.assertFalse(self.loan.calls.exists())

    def test_call_stores_original_and_masks_history(self):
        token = self.detail().context["receiver_token"]
        response = self.client.post(self.url("add_call"), {"body": "상담 원문", "receiver_token": token},
                                    HTTP_X_CALL_FORM="1")
        self.assertEqual(self.loan.calls.get().receiver, self.customer.phone)
        for page in (response, self.detail()):
            self.assertContains(page, "상담 원문")
            self.assertContains(page, "010-****-2222", count=2 if page is response else 4)
            self.assertNotContains(page, self.customer.phone)

    def test_call_record_masks_old_number(self):
        old = "010-1234-5678"
        note = self.loan.calls.create(author=self.worker, receiver=old, agent="상담자", body="이전 상담")
        self.client.force_login(self.manager)
        for action in ("edit", "delete"):
            page = self.client.get(reverse("record_action", args=[self.loan.pk, "call", note.pk, action]))
            self.assertContains(page, "010-****-5678")
            self.assertNotContains(page, old)
        self.assertNotContains(self.detail(), old)

    def test_dial(self):
        self.assertEqual(self.client.post(self.url("customer_dial")).json(), {"number": "01011112222"})
        self.customer.phone = "010-1234"
        self.customer.save()
        self.assertEqual(self.client.post(self.url("customer_dial")).status_code, 400)

    @patch("customers.views.overdue_charges", return_value=100)
    @patch("customers.views.payment_status", return_value=(7, "독촉장 검토"))
    def test_notice_keeps_recipient_address(self, status, charges):
        AccountStatement.objects.create(
            loan=self.loan, account="DEMO", checked_at=timezone.now(), charges=[], deposits=[])
        self.assertContains(self.client.get(self.url("notice_preview")), self.customer.address)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url("notice_preview")).status_code, 404)

    def test_original_responses_not_cached(self):
        for response in (self.reveal(), self.client.post(self.url("customer_form")),
                         self.client.post(self.url("customer_dial"))):
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])

    def test_phone_search_no_echo(self):
        response = self.client.post(self.url("loan_search"), {"field": "phone", "query": self.customer.phone})
        self.assertContains(response, "***-****-2222")
        self.assertNotContains(response, self.customer.phone)
