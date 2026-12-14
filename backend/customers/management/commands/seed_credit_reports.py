from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction

from customers.models import Customer, DemoCreditReport, DemoExternalDebt


class Command(BaseCommand):
    help = "2026년 실습 회원 1~10번의 모의 타기관 보고서를 준비합니다."

    @transaction.atomic
    def handle(self, *args, **options):
        created = 0
        for index in range(1, 11):
            customer = Customer.objects.filter(member_number=f"26-{index:08d}").first()
            if not customer or index == 4:
                continue
            report, new = DemoCreditReport.objects.get_or_create(
                customer=customer, defaults={"as_of": date(2026, 12, 9)}
            )
            for age, nice, kcb in [(30, 760, 721), (0, 748, 716)]:
                customer.scores.get_or_create(
                    as_of=report.as_of - timedelta(days=age),
                    defaults={"nice": nice - index * 4, "kcb": kcb - index * 3},
                )
            if not new:
                continue
            created += 1
            if index in (3, 8):
                continue  # 조회는 완료됐지만 타기관 대출이 없는 사례
            DemoExternalDebt.objects.create(report=report, lender="가상은행 A",
                product="신용대출", balance=8_000_000 + (index-1)*500_000)
            if index <= 2 or index % 2 == 0:
                DemoExternalDebt.objects.create(report=report, lender="가상캐피탈 B",
                    product="자동차담보대출", balance=12_000_000,
                    overdue=350_000 if index in (2, 6) else 0)
        self.stdout.write(f"모의 보고서 {created}건을 새로 등록했습니다.")
