import json
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from customers.models import AccountStatement, Customer, Loan


class Command(BaseCommand):
    help = "별도의 실습 채권에 오늘 기준 모의 가상계좌 자료를 반영합니다."

    def add_arguments(self, parser):
        parser.add_argument("--paid", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        now = timezone.now()
        today = timezone.localdate(now)
        # 직전 월 약정 회차를 사용하면 실행 날짜에 관계없이 검증할 수 있습니다.
        last_month = today.replace(day=1) - timedelta(days=1)
        due = last_month.replace(day=10)
        account = "DEMO-VA-001"
        statement = AccountStatement.objects.filter(account=account).first()
        if statement:
            loan = statement.loan
        else:
            if Customer.objects.filter(member_number="DEMO-BANK").exists():
                raise CommandError("실습 회원번호가 사용 중입니다.")
            customer = Customer.objects.create(member_number="DEMO-BANK", name="입금테스트",
                birth_prefix="900101", phone="010-0000-0000")
            loan = Loan.objects.create(customer=customer, name="가상계좌 실습", principal=1000000,
                balance=1000000, start_date=due-timedelta(days=30), due_date=due+timedelta(days=365),
                payment_day=10, repayment="실습 회차", installment=100000)
        deposits = [{"id": "demo-transfer", "posted": today.isoformat(), "amount": 100000}] if options["paid"] else []
        data = {"account": account, "checked_at": now.isoformat(), "complete": True,
                "charges": [{"id": "demo-charge", "due": due.isoformat(), "amount": 100000}],
                "deposits": deposits}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "statement.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            call_command("import_statement", str(path), loan=loan.pk)
