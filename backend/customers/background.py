from django.contrib.auth.decorators import login_required
from django.db import DatabaseError, transaction
from django.http import Http404, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from kombu.exceptions import OperationalError
from redis import RedisError

from .models import ScanJob
from .scan_history import finish_job
from .job_log import job_id, log, trace_job
from .scan_jobs import ACTIVE, allowed_scans, current, job_key, transition
from .serializers import BackgroundScanSerializer
from .tasks import compare_scan


@transaction.non_atomic_requests
@login_required
@never_cache
@require_http_methods(["GET", "POST"])
@trace_job
def background_scan(request, pk, doc):
    if not allowed_scans(request.user, pk, doc).exists():
        raise Http404
    key = job_key(request.user.pk, pk, doc)
    try:
        if request.method == "POST":
            serializer = BackgroundScanSerializer(data=request.POST)
            if not serializer.is_valid():
                return JsonResponse({"message": "분석 요청을 확인하세요."}, status=400)
            job = job_id.get()
            if transition(key, job, "QUEUED"):
                # autocommit으로 이력 저장을 끝낸 뒤에만 Worker에 전달한다.
                try:
                    row = ScanJob.objects.create(job_id=job, user_id=request.user.pk,
                                                 loan_id=pk, scan_id=doc)
                except DatabaseError:
                    log.error("history_error job_id=%s", job)
                    transition(key, job, "FAILED", "작업 이력 저장에 실패했습니다.")
                    return JsonResponse({"message":"작업 이력 저장 실패"}, status=503)
                try:
                    compare_scan.apply_async(args=(request.user.pk, pk, doc),
                                             task_id=job, expires=540, retry=False)
                except (OperationalError, RedisError, OSError):
                    finish_job(row, "FAILED", "PUBLISH_ERROR")
                    transition(key, job, "FAILED", "작업을 등록하지 못했습니다. 다시 시도하세요.")
                    raise
                log.info("job_enqueued job_id=%s", job)
        data = current(key)
    except (OperationalError, RedisError, OSError):
        return JsonResponse({"message":"대기열 연결 실패 · 기존 분석 기능을 이용하세요."}, status=503)
    return JsonResponse(data, status=202 if data["status"] in ACTIVE else 200)
