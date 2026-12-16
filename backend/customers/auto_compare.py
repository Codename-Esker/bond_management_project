"""등록 전에 OCR 원문을 로컬 Qwen 및 규칙 분석 결과와 대조한다."""
import re
from http.client import HTTPException

from .ai_client import call_ai

REQUIRED = {
    "rehab": {
        "변제계획서": ("사건번호", "월 변제금", "변제횟수", "총 변제예정액"),
        "개인회생 개시결정문": ("사건번호", "법원명", "개시결정일"),
        "개인회생 인가결정문": ("사건번호", "법원명", "인가일"),
    },
    "bankruptcy": {"파산선고 결정문": ("사건번호", "법원명", "선고일", "결정 내용")},
    "recovery": {"신용회복": ("접수번호", "확정일", "조정금액", "월 상환금", "상환기간")},
}
MATCH = "Qwen 대조 일치"


def compact(value):
    return "".join(str(value).split())


def check_upload(text, kind, number, plan, status):
    if not number or not status.startswith("자동 인식"):
        return False, "문서 번호 미확인" if not number else status
    # 전체 변제계획과 개별 채권자 배정표를 혼합하지 않는다.
    if kind == "rehab" and "변제계획서" in compact(text):
        if compact(text).count("사건번호") != 1 or compact(text).count("변제계획서") != 1:
            return False, "한 사건의 문서만 선택하세요."
        text = re.split(r"(?m)^.*(?:채\s*권\s*자\s*명|채\s*권\s*번\s*호).*$", text, maxsplit=1)[0]
    if not text.strip() or len(text) > 4000:
        return False, "AI 비교 범위를 확인하세요. 최대 4,000자입니다."
    try:
        result = call_ai("/document/compare", {"text": text})
    except (HTTPException, OSError, ValueError):
        return False, "AI 서버 연결 실패 · 8020 서버와 모델 상태를 확인하세요."
    rules, ai = result.get("rules"), result.get("ai")
    if not isinstance(rules, dict) or not isinstance(ai, dict):
        return False, str(result.get("message") or "AI 응답 확인 필요")[:95]
    doc = rules.get("document_type")
    keys = REQUIRED[kind].get(doc) if isinstance(doc, str) else None
    fields = rules.get("fields")
    if not keys or not isinstance(fields, dict) or fields.keys() != ai.keys():
        return False, "분류 또는 분석 항목 확인 필요"
    missing = [k for k in keys if fields.get(k) in (None, "", 0)]
    if missing:
        return False, "필수 항목 미확인 · " + ", ".join(missing)
    for k, value in fields.items():
        if type(value) is not type(ai[k]) or value != ai[k]:
            return False, f"{k} · 규칙과 AI 불일치"
    if doc == "변제계획서" and rules.get("amount_check") != "일치":
        return False, "월 변제금과 총액 검산 필요"

    # 실제 Django 표시값도 대조한다. 표시하지 않은 누락값을 일치로 간주하지 않는다.
    expected = {keys[0]: number}
    for key, value in plan.get("summary", {}).items():
        label = "최초 납입일" if key == "첫 납입일" else key
        if label in ("조정 금액", "월 상환금"):
            value = int(value.replace(",", "").removesuffix("원"))
        expected[compact(label)] = value
    for key, label in (("monthly", "월변제금"), ("months", "변제기간"),
                       ("count", "변제횟수"), ("total", "총변제예정액")):
        if key in plan:
            expected[label] = f"{plan[key]}개월" if key == "months" else plan[key]
    actual = {compact(k): v for k, v in fields.items()}
    for key in keys:
        if compact(key) not in expected:
            return False, f"{key} · 등록값 누락"
    for key, value in expected.items():
        if compact(actual.get(key)) != compact(value):
            return False, f"{key} · 등록값 대조 필요"
    optional = [key for key, value in fields.items() if value is None]
    note = " · 미확인 " + ", ".join(optional) if optional else ""
    return True, MATCH + " · " + doc + note
