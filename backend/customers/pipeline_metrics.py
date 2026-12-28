"""등록 원본 재분석만 집계한다. 원문, 사용자 및 작업 ID는 조회하지 않는다."""
import os
from datetime import timedelta

from django.utils import timezone
from django.db import DatabaseError
from django.db.models import Count, F, Q, Sum
from django.http import HttpResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from redis import Redis, RedisError

from config.celery import broker
from kombu.exceptions import OperationalError
from config.worker_probe import legacy_pong, pong_key
from .models import ScanJob

queue = Redis.from_url(broker, socket_connect_timeout=0.5, socket_timeout=0.5)
OUTCOMES = ("DONE", "REVIEW", "FAILED")


def job_totals():
    # 한 번의 집계로 웹/워커 프로세스가 공유하는 누적값을 읽는다.
    started = Q(started_at__gte=F("created_at"))
    finished = Q(status__in=OUTCOMES, finished_at__gte=F("created_at"))
    now = timezone.now()
    recent = finished & Q(finished_at__gt=now - timedelta(minutes=5), finished_at__lte=now)
    waiting = Q(status="QUEUED", created_at__lte=now - timedelta(seconds=60))
    stale_queue = Q(status="QUEUED", created_at__lte=now - timedelta(seconds=540))
    running = Q(status="RUNNING")
    stale_run = running & (Q(started_at__isnull=True) | Q(started_at__lte=now - timedelta(minutes=10)))
    return ScanJob.objects.aggregate(
        running=Count("status", filter=running & ~stale_run),
        delayed=Count("status", filter=waiting & ~stale_queue),
        stale=Count("status", filter=stale_run | stale_queue),
        recent=Count("status", filter=recent),
        failed_recent=Count("status", filter=recent & Q(status="FAILED")),
        requests=Count("*"),
        **{state: Count("status", filter=Q(status=state)) for state in OUTCOMES},
        wait_n=Count("started_at", filter=started),
        wait_time=Sum(F("started_at") - F("created_at"), filter=started),
        total_n=Count("finished_at", filter=finished),
        total_time=Sum(F("finished_at") - F("created_at"), filter=finished),
    )


def duration(lines, name, help_text, count, duration):
    seconds = duration.total_seconds() if duration is not None else 0
    lines.extend([f"# HELP {name} {help_text}", f"# TYPE {name} summary",
                  f"{name}_count {count}", f"{name}_sum {seconds:.6f}"])


def gauge(lines, name, help_text, value):
    lines.extend([f"# HELP {name} {help_text}", f"# TYPE {name} gauge", f"{name} {value}"])


def operation_metrics(lines, data):
    # 5분 동안 종료된 행이 없으면 실패율은 정의되지 않는다.
    count = data["recent"]
    gauge(lines, "bond_scan_running", "Non-stale RUNNING scan records.", data["running"])
    gauge(lines, "bond_scan_long_wait", "QUEUED scans aged 60 to under 540 seconds.", data["delayed"])
    gauge(lines, "bond_scan_stale", "Unfinished scan records past the monitoring cutoff.", data["stale"])
    gauge(lines, "bond_scan_finished_5m", "Scans finished in the last five minutes.", count)
    gauge(lines, "bond_scan_per_minute_5m", "Mean scan terminations per minute over five minutes.", count / 5)
    if count:
        gauge(lines, "bond_scan_failure_percent_5m", "Percent FAILED among recent terminations.",
              100 * data["failed_recent"] / count)


@never_cache
@require_GET
def pipeline_metrics(request):
    try:
        data = job_totals()
    except DatabaseError:
        return HttpResponse("Scan history unavailable\n", status=503, content_type="text/plain")
    lines = [
        "# HELP bond_scan_requests_total Unique recorded scan requests including publish failures.",
        "# TYPE bond_scan_requests_total counter",
        f'bond_scan_requests_total {data["requests"]}',
        "# HELP bond_scan_finished_total Terminal scan records by outcome.",
        "# TYPE bond_scan_finished_total counter",
    ]
    for state in OUTCOMES:
        lines.append(f'bond_scan_finished_total{{status="{state}"}} {data[state]}')

    lines += ["# HELP bond_queue_read_ok Whether Redis queue length was read.",
              "# TYPE bond_queue_read_ok gauge"]
    try:
        depth = queue.llen("celery")
    except (RedisError, OSError):
        lines.append("bond_queue_read_ok 0")
    else:
        lines += ["bond_queue_read_ok 1",
                  "# HELP bond_queue_depth Waiting messages in the default Celery queue.",
                  "# TYPE bond_queue_depth gauge", f"bond_queue_depth {depth}"]

        kubernetes = os.environ.get("BOND_WORKER_ROLE") == "business"
        roles = ("business", "practice") if kubernetes else ("compose",)
        for role in roles:
            try:
                fresh = queue.exists(pong_key(role))
                legacy = kubernetes and not fresh and legacy_pong(queue, role)
            except (RedisError, OperationalError, OSError, ValueError):
                continue  # 조회 실패는 응답 없음(0)과 구분합니다.
            prefix = f"{role}_" if kubernetes else ""
            gauge(lines, f"bond_{prefix}worker_recent_pong",
                  f"Recent {role} worker response.", int(fresh or legacy))
            if kubernetes:
                gauge(lines, f"bond_{role}_worker_legacy", "Direct legacy worker response.", int(legacy))

    operation_metrics(lines, data)
    duration(lines, "bond_scan_wait_seconds", "Time from record creation to worker start.",
             data["wait_n"], data["wait_time"])
    duration(lines, "bond_scan_total_seconds", "Time from creation to final status timestamp.",
             data["total_n"], data["total_time"])
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; version=0.0.4; charset=utf-8")
