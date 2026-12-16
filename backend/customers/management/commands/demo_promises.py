from datetime import timedelta
from types import SimpleNamespace

from django.core.management.base import BaseCommand
from django.utils import timezone

from customers.promise_status import evaluate


class Command(BaseCommand):
    help = "가상 입금과 납입 약속으로 이행 판정을 확인합니다. DB를 변경하지 않습니다."

    def handle(self, *args, **options):
        now = timezone.now()
        today = timezone.localdate(now)
        yesterday = today - timedelta(days=1)
        entry = SimpleNamespace(pk=1, created_at=now - timedelta(days=2), promise_amount=300000)
        for due, paid, checked in [
            (today, 0, now), (yesterday, 300000, now), (yesterday, 100000, now),
            (yesterday, 0, now), (yesterday, 0, now - timedelta(days=1)),
        ]:
            entry.promise_date = due
            rows = [{"posted": yesterday.isoformat(), "amount": paid}] if paid else []
            statement = SimpleNamespace(checked_at=checked, deposits=rows)
            info = evaluate([entry], statement, today)[1]
            self.stdout.write(f"{info['state']} · 약속일 {due} · 약속 300,000원 · 자료상 입금 {paid:,}원 {info['note']}")
