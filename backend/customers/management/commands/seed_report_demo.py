from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from customers.models import AccountStatement, Customer, DemoCreditReport, Loan


class Command(BaseCommand):
    help = "두 팝업을 비교할 수 있도록 별도 가상 회원 DEMO-REPORT와 계약 2건을 추가합니다."

    def add_arguments(self, parser):
        parser.add_argument("--owner", required=True)

    @transaction.atomic
    def handle(self, *args, **options):
        owner = get_user_model().objects.filter(username=options["owner"], is_active=True, is_superuser=False).first()
        if not owner:
            raise CommandError("활성 근무자 아이디를 입력하세요.")
        if Customer.objects.filter(member_number="DEMO-REPORT").exists():
            self.stdout.write("이미 등록된 DEMO-REPORT 자료를 유지했습니다.")
            return
        today = timezone.localdate()
        customer = Customer.objects.create(member_number="DEMO-REPORT", name="김민준(실습)",
                                           birth_prefix="900101", phone="010-0000-0000")
        customer.scores.create(as_of=today - timedelta(days=30), nice=742, kcb=703)
        customer.scores.create(as_of=today, nice=728, kcb=694)
        report = DemoCreditReport.objects.create(customer=customer, as_of=today, public_info="조회 결과 없음")
        report.debts.create(lender="가상 A은행", product="신용대출", balance=6500000)
        report.debts.create(lender="가상 B캐피탈", product="차량담보대출", balance=3200000,
                            overdue=320000, overdue_since=today - timedelta(days=14))
        report.debts.create(lender="가상 C카드", product="장기카드대출", balance=1800000)
        due = today.replace(day=25)
        if due >= today:
            due -= relativedelta(months=1)
        start = due - relativedelta(months=17)
        loan = Loan.objects.create(customer=customer, primary_owner=owner, name="신용대출",
            contract_number="DEMO-LN-01", principal=14400000, balance=8000000, start_date=start,
            due_date=start + relativedelta(months=36), payment_day=25, repayment="원금균등분할",
            installment=448000, interest_rate="7.20", penalty_rate="10.20", installment_count=36)
        charges, deposits = [], []
        for i in range(36):
            day = (start + relativedelta(months=i+1)).isoformat()
            interest = (36 - i) * 2400
            charges.append({"id": f"fee-{i+1}", "due": day, "amount": 400000 + interest,
                            "principal": 400000, "interest": interest})
            if i < 16:
                deposits.append({"id": f"paid-{i+1}", "posted": day, "amount": 400000 + interest,
                                 "owners": [[owner.pk, owner.get_full_name() or owner.username], [None, "미배정"]]})
        AccountStatement.objects.create(loan=loan, account="DEMO-REPORT-VA", checked_at=timezone.now(),
                                        charges=charges, deposits=deposits)
        Loan.objects.create(customer=customer, primary_owner=owner, name="차량담보대출",
            contract_number="DEMO-LN-02", principal=12000000, balance=12000000, start_date=today,
            due_date=today + relativedelta(months=36), payment_day=today.day, repayment="원리금균등상환",
            installment=380000, installment_count=36)
        self.stdout.write("DEMO-REPORT 등록 완료 · 모의 입금 16건은 회수 통계에도 포함됩니다.")
