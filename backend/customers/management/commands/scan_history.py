from django.core.management.base import BaseCommand
from django.utils.timezone import localtime

from customers.models import ScanJob
from customers.scan_history import display_status, times


class Command(BaseCommand):
    help = "최근 원본 재분석 20건 조회 · STALE은 10분 넘게 종료가 확인되지 않은 작업"

    def handle(self, **options):
        self.stdout.write("요청 시각(KST) | job_id | 상태 | 결과 코드 | 대기ms / 처리ms / 전체ms")
        for row in ScanJob.objects.order_by("-created_at")[:20]:
            stamp = localtime(row.created_at).strftime("%Y-%m-%d %H:%M:%S")
            duration = " / ".join(map(str, times(row)))
            self.stdout.write(f"{stamp} | {row.pk} | {display_status(row)} | "
                              f"{row.result_code or '-'} | {duration}")
