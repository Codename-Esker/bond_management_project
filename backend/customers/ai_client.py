"""로컬 FastAPI에만 연결한다. 원문과 응답은 별도로 저장하지 않는다."""
import os
import json
from http.client import HTTPConnection, HTTPException

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .access import assigned_loans
from .models import CaseScan


def call_ai(path, payload):
    binary = isinstance(payload, bytes)
    body = payload if binary else json.dumps(payload, ensure_ascii=False).encode()
    mime = "application/octet-stream" if binary else "application/json"
    host = "ai" if os.getenv("BOND_IN_COMPOSE") == "1" else "127.0.0.1"
    connection = HTTPConnection(host, 8020, timeout=150)
    try:
        connection.request("POST", path, body, {"Content-Type": mime})
        response = connection.getresponse()
        result = json.loads(response.read(1024 * 1024))
        if not isinstance(result, dict):
            raise ValueError
        if response.status != 200:
            detail = result.get("detail")
            return {"message": detail if isinstance(detail, str) else "입력 형식을 확인하세요."}
        return result
    finally:
        connection.close()


@login_required
@never_cache
@require_POST
def analyze_scan(request, pk, doc):
    def allowed():
        return CaseScan.objects.exclude(original=b"").filter(case__loan__in=assigned_loans(request.user),
                                       case__loan_id=pk, is_capture=False, pk=doc)

    scan = get_object_or_404(allowed().select_related("case"))
    action = request.POST.get("mode")
    if action == "extract":
        path = "/document/extract"
        if request.POST.get("force") == "on":
            path += "?force_ocr=true"
        payload = bytes(scan.original)
    elif action in ("rules", "ai"):
        text = request.POST.get("text", "").strip()
        company = request.POST.get("company", "").strip()
        number = request.POST.get("number", "").strip()
        if not text or len(text) > 30000 or (not company and (number or len(text) > 4000 and action == "ai")):
            return JsonResponse({"message": "원문 길이와 당사명을 확인하세요. AI 비교는 4,000자 이내입니다."}, status=400)
        payload = {"text": text}
        path = "/document/compare" if action == "ai" else "/document/analyze"
        if company:
            path = "/document/allocation"
            payload.update(company=company, number=number, ai=action == "ai")
    else:
        return JsonResponse({"message": "지원하지 않는 요청입니다."}, status=400)
    try:
        result = call_ai(path, payload)
    except (OSError, HTTPException, ValueError):
        return JsonResponse({"message": "AI 서버(8020)를 확인하세요. 수동 검토는 계속할 수 있습니다."}, status=503)
    # 추론 중 담당자가 바뀌어도 원문이 반환되지 않도록 다시 확인한다.
    get_object_or_404(allowed().only("id"))
    return JsonResponse(result)
