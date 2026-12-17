"""로컬 FastAPI에만 연결한다. 원문과 응답은 별도로 저장하지 않는다."""
import os
from uuid import uuid4
import json
from http.client import HTTPConnection, HTTPException

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .access import assigned_loans
from .models import CaseScan
from .job_log import job_id, log, trace_job
from .serializers import ScanAnalysisSerializer


def call_ai(path, payload):
    binary = isinstance(payload, bytes)
    body = payload if binary else json.dumps(payload, ensure_ascii=False).encode()
    mime = "application/octet-stream" if binary else "application/json"
    host = "ai" if os.getenv("BOND_IN_COMPOSE") == "1" else "127.0.0.1"
    connection = HTTPConnection(host, 8020, timeout=150)
    key = job_id.get() or uuid4().hex
    try:
        log.info("ai_request job_id=%s", key)
        connection.request("POST", path, body, {"Content-Type": mime, "X-Job-ID": key})
        response = connection.getresponse()
        result = json.loads(response.read(1024 * 1024))
        if not isinstance(result, dict):
            raise ValueError
        log.info("ai_response job_id=%s http=%s", key, response.status)
        if response.status != 200:
            detail = result.get("detail")
            return {"message": detail if isinstance(detail, str) else "입력 형식을 확인하세요."}
        return result
    except (OSError, HTTPException, ValueError) as exc:
        log.error("ai_failure job_id=%s error_type=%s", key, type(exc).__name__)
        raise
    finally:
        connection.close()


@login_required
@never_cache
@require_POST
@trace_job
def analyze_scan(request, pk, doc):
    def allowed():
        return CaseScan.objects.exclude(original=b"").filter(case__loan__in=assigned_loans(request.user),
                                       case__loan_id=pk, is_capture=False, pk=doc)

    scan = get_object_or_404(allowed().select_related("case"))
    serializer = ScanAnalysisSerializer(data=request.POST)
    if not serializer.is_valid():
        log.warning("analysis_rejected job_id=%s", job_id.get())
        message = next(iter(serializer.errors.values()))[0]
        return JsonResponse({"message": str(message)}, status=400)

    data = serializer.validated_data
    action = data["mode"]
    if action == "extract":
        path = "/document/extract"
        if data["force"]:
            path += "?force_ocr=true"
        payload = bytes(scan.original)
    else:
        payload = {"text": data["text"]}
        path = "/document/compare" if action == "ai" else "/document/analyze"
        if data["company"]:
            path = "/document/allocation"
            payload.update(company=data["company"], number=data["number"], ai=action == "ai")
    try:
        result = call_ai(path, payload)
    except (OSError, HTTPException, ValueError):
        return JsonResponse({"message": "AI 서버(8020)를 확인하세요. 수동 검토는 계속할 수 있습니다."}, status=503)
    # 추론 중 담당자가 바뀌어도 원문이 반환되지 않도록 다시 확인한다.
    get_object_or_404(allowed().only("id"))
    return JsonResponse(result)
