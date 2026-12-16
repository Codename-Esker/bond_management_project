from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Customer, Loan, AccountStatement, CollectionEntry


class BoardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.worker = users.create_user(username="worker", first_name="김담당")
        cls.other = users.create_user(username="other", first_name="이담당")
        cls.admin = users.create_user(username="manager", is_superuser=True)
        cls.today = timezone.localdate()
        cls.url = reverse("promise_board")
        cls.missed = cls.add(1, -2, 0, cls.worker)
        cls.partial = cls.add(2, -1, 100000, cls.other, cls.worker)
        cls.due = cls.add(3, 0, 0, cls.worker)
        cls.review = cls.add(4, -1, None, cls.worker)
        cls.future = cls.add(5, 1, 0, cls.worker)
        cls.done = cls.add(6, 0, 300000, cls.worker)
        cls.foreign = cls.add(7, 0, 0, cls.other)
        cls.unassigned = cls.add(8, 0, 0, None)

    @classmethod
    def add(cls, index, offset, paid, owner, second=None):
        today = cls.today
        names = ["가상고객", "김서준", "이수빈", "최하린", "박지호", "정윤서", "한시우", "윤도현", "장서영"]
        customer = Customer.objects.create(member_number=f"26-{index:08}", name=names[index],
                                           birth_prefix="900101", phone="010-0000-0000")
        loan = Loan.objects.create(customer=customer, primary_owner=owner, secondary_owner=second,
            name="신용대출" if index%2 else "자동차담보대출", principal=5000000, balance=3000000,
            start_date=today-timedelta(days=100), due_date=today+timedelta(days=200),
            payment_day=15, repayment="분할", installment=300000)
        entry = loan.collection_entries.create(author=cls.worker, result="납입 약속", channel="전화",
            note="실습", promise_date=today+timedelta(days=offset), promise_amount=300000)
        CollectionEntry.objects.filter(pk=entry.pk).update(created_at=timezone.now()-timedelta(days=4))
        if paid is not None:
            deposits = [dict(id="1", amount=paid, posted=(today-timedelta(days=2)).isoformat())] if paid else []
            AccountStatement.objects.create(loan=loan, account=f"demo-{index}", checked_at=timezone.now(),
                                            charges=[], deposits=deposits)
        return loan

    def setUp(self):
        self.client.force_login(self.worker)

    def test_worker_scope(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context["page"].paginator.count, 4)
        self.assertEqual(response.context["people"], 4)
        self.assertEqual(response.context["total"], 1200000)
        self.assertContains(response, "200,000원")
        self.assertContains(response, reverse("loan_detail", args=[self.due.pk])+"#calls")
        self.assertNotContains(response, self.foreign.customer.name)
        self.assertNotContains(response, self.unassigned.customer.name)
        self.assertNotContains(response, "010-0000")
        self.assertIn("no-store", response["Cache-Control"])

    def test_tabs(self):
        for key, expected in [("missed", self.missed), ("partial", self.partial), ("today", self.due),
                              ("next", self.future), ("done", self.done), ("check", self.review)]:
            result = self.client.get(self.url, {"tab":key})
            self.assertEqual([p.loan_id for p in result.context["page"]], [expected.pk])
        self.assertEqual(self.client.get(self.url, {"tab":"all"}).context["page"].paginator.count, 6)

    def test_permissions(self):
        self.assertEqual(self.client.get(self.url, {"owner":self.other.pk}).status_code, 400)
        self.assertEqual(self.client.get(self.url, {"owner":"secondary"}).context["people"], 1)
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_manager(self):
        self.client.force_login(self.admin)
        for owner, number in [("",8),("none",1),(self.other.pk,2),(self.worker.pk,6)]:
            self.assertEqual(self.client.get(self.url, {"tab":"all", "owner":owner}).context["people"], number)

    def test_reassigned(self):
        Loan.objects.filter(pk=self.due.pk).update(primary_owner=self.other)
        self.assertNotContains(self.client.get(self.url), self.due.customer.name)

    def test_overlap_and_pagination(self):
        for i in range(26):
            self.due.collection_entries.create(author=self.worker, channel="전화", result="납입 약속",
                note="추가", promise_date=self.today, promise_amount=10000)
        page = self.client.get(self.url, {"tab":"today","page":2}).context
        self.assertEqual(page["people"], 1)
        self.assertEqual(len(page["page"]), 2)
        self.assertEqual(page["total"], 560000)

    def test_check_today_once(self):
        self.due.statement.deposits = [{"id":"t","posted":self.today.isoformat(),"amount":100000}]
        self.due.statement.save()
        self.due.collection_entries.update(created_at=timezone.now()-timedelta(seconds=1))
        result = self.client.get(self.url)
        counts = {k:n for k, label, n in result.context["tabs"]}
        self.assertEqual((counts["work"],counts["today"],counts["check"]), (4,1,2))
