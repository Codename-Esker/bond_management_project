import re
from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from customers.models import AccountStatement, Customer, Loan, issue_member_number


NAMES = ["김가람", "이서윤", "박도현", "최하린", "정시우", "강유진", "한지민", "윤서준", "임다온", "송민재"]


class Command(BaseCommand):
    help = "기존 고객을 포함해 일반 실습 고객을 10명까지 채웁니다."

    @transaction.atomic
    def handle(self, *args, **options):
        demo_customer_ids = AccountStatement.objects.filter(account="DEMO-VA-001").values("loan__customer_id")
        regular = Customer.objects.exclude(pk__in=demo_customer_ids).exclude(member_number="DEMO-BANK")
        customers = list(regular.order_by("pk"))
        for customer in customers:
            if not re.fullmatch(r"[0-9]{2}-[0-9]{8}", customer.member_number):
                customer.member_number = issue_member_number()
                customer.save(update_fields=["member_number"])

        for i in range(len(customers), 10):
            customer = Customer.objects.create(
                name=NAMES[i], birth_prefix=f"9{i}0315", phone=f"010-0000-{1001+i}",
                address=f"예시시 가상로 {12+i}", company="가상상사",
            )
            Loan.objects.create(
                customer=customer, name=["신용대출", "주택담보대출", "자동차담보대출"][i % 3],
                principal=10000000 + i * 1000000, balance=8000000 + i * 500000,
                start_date=date(2026, 1, 10), due_date=date(2030, 1, 10),
                payment_day=10, repayment="원리금균등상환", installment=250000 + i * 10000,
            )
        self.stdout.write(f"일반 고객 {regular.count()}명 · 신규 추가 {max(0, 10-len(customers))}명")
