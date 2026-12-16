import json
import re
from http.client import HTTPException

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .ai_client import call_ai


CATALOG = settings.BASE_DIR.parent / "ai_service" / "app" / "manual" / "guides.json"


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def manual(request):
    guides = json.loads(CATALOG.read_text(encoding="utf-8"))
    index = {g["id"]: g for g in guides}
    groups = {}
    for guide in guides:
        groups.setdefault(guide["group"], []).append(guide)
    selected = request.GET.get("guide", "M05")
    question, notice, mode = "", "", "guide"
    results = [index.get(selected, index["M05"])]
    if request.method == "POST":
        question = request.POST.get("question", "").strip()
        results = []
        if not 1 <= len(question) <= 300:
            question = ""
            notice = "업무 질문을 1~300자로 입력하세요."
        elif re.search(r"(?:[0-9][\s.()-]*){6,}|@|\d{4}\s*개회", question):
            question = ""
            notice = "개인정보나 식별번호를 빼고 업무 절차만 질문하세요."
        else:
            try:
                payload = {"question": question, "ai": request.POST.get("mode") == "ai"}
                data = call_ai("/manual/search", payload)
                mode = data.get("mode")
                if mode not in ("keyword", "ai", "fallback", "no_match"):
                    raise ValueError
                for item in data["results"][:3]:
                    results.append(index[item["id"]])
                if mode == "fallback":
                    notice = "Qwen을 사용할 수 없어 키워드로 검색했습니다."
                elif mode == "no_match":
                    notice = "AI가 추천한 항목이 없어 키워드 검색 결과를 표시합니다."
                if not results:
                    notice = (notice if mode == "fallback" else "") + " 관련 자료가 없습니다. 목차를 확인하거나 관리자에게 문의하세요."
            except (HTTPException, OSError, ValueError, TypeError, KeyError):
                notice = "검색 서버(8020)의 실행 상태와 버전을 확인하세요. 아래 목차는 계속 열 수 있습니다."
    return render(request, "customers/manual.html", {
        "groups": groups, "question": question, "results": results,
        "notice": notice, "mode": mode, "count": len(guides),
    })
