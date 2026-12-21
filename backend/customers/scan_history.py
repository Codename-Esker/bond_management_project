"""작업별 시각과 판정 코드만 저장한다. Redis 화면 메시지는 DB에 복사하지 않는다."""
from datetime import timedelta

from django.utils import timezone

from .job_log import log
from .models import ScanJob


def elapsed(start, end):
    if start is None or end is None:
        return "-"
    return round((end - start).total_seconds() * 1000, 1)


def times(row):
    return (elapsed(row.created_at, row.started_at),
            elapsed(row.started_at, row.finished_at),
            elapsed(row.created_at, row.finished_at))


def start_job(job, user_id, loan_id, scan_id):
    rows = ScanJob.objects.filter(pk=job, user_id=user_id, loan_id=loan_id,
                                  scan_id=scan_id, status="QUEUED")
    now = timezone.now()
    if not rows.update(status="RUNNING", started_at=now):
        return None
    row = ScanJob.objects.get(pk=job)
    log.info("worker_start job_id=%s queue_ms=%s", job, times(row)[0])
    return row


def finish_job(row, status, code):
    now = timezone.now()
    if not ScanJob.objects.filter(pk=row.pk, status=row.status, finished_at=None).update(
            status=status, result_code=code, finished_at=now):
        return False
    row.finished_at = now
    event = "worker_end" if row.started_at else "enqueue_failed"
    log.info("%s job_id=%s status=%s result=%s queue_ms=%s processing_ms=%s total_ms=%s",
             event, row.pk, status, code, *times(row))
    return True


def display_status(row):
    # 오래된 미완료 건을 성공/실패로 추정하지 않는다.
    if row.status in ("QUEUED", "RUNNING"):
        if timezone.now() - (row.started_at or row.created_at) > timedelta(minutes=10):
            return "STALE"
    return row.status
