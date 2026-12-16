"""입력한 유형에 맞는 명시적 항목만 저장한다. OCR 전문은 저장하지 않는다."""
import re
from datetime import date

from .plan_reader import parse_plan

LABELS = {
    "rehab": ("법원명", "접수일", "개시결정일", "인가일", "신고기간", "결정내용"),
    "bankruptcy": ("법원명", "접수일", "선고일", "면책결정일", "결정내용", "파산관재인"),
    "recovery": ("접수일", "확정일", "조정유형", "조정금액", "월상환금", "상환기간", "첫납입일"),
}
ALIASES = {
    "법원": "법원명", "파산선고일": "선고일", "인가결정일": "인가일",
    "채무조정유형": "조정유형", "채무조정확정일": "확정일", "채무조정금액": "조정금액",
    "월납입금": "월상환금", "월납입액": "월상환금", "월상환액": "월상환금", "최초납입일": "첫납입일",
}
TITLES = {
    "rehab": ("개인회생", "변제계획서", "개인회생개시결정문", "개인회생인가결정문"),
    "bankruptcy": ("파산선고결정문", "파산선고결정", "파산", "면책결정문"),
    "recovery": ("신용회복", "신용회복위원회", "채무조정확정통지서", "신용회복확정통지서"),
}


def normalize(label, value):
    if label.endswith("일"):
        parts = re.fullmatch(r"(\d{4})[./년-](\d{1,2})[./월-](\d{1,2})[일.]?", value)
        if parts and 1900 <= int(parts[1]) <= 2100:
            return date(*map(int, parts.groups())).isoformat()
        raise ValueError
    if label in ("조정금액", "월상환금"):
        if not re.fullmatch(r"(?:\d{1,15}|\d{1,3}(?:,\d{3}){1,4})원", value):
            raise ValueError
        return f"{int(value[:-1].replace(',', '')):,}원"
    if label == "상환기간" and not re.fullmatch(r"\d{1,4}(?:개월|회|년)", value):
        raise ValueError
    return value


def summarize(text, kind):
    lines = [re.sub(r"\s+", "", line) for line in text.splitlines()]
    if any(title in lines for key, titles in TITLES.items() if key != kind for title in titles):
        raise ValueError("선택한 유형과 문서 제목이 다릅니다.")
    allowed = LABELS[kind] + ("사건번호", "접수번호")
    keys = sorted(set(allowed) | set(ALIASES), key=len, reverse=True)
    values, refs, uncertain = {}, set(), set()
    for line in lines:
        label = next((key for key in keys if line.startswith(key)), None)
        if not label:
            continue
        raw = line[len(label):].lstrip(":：|")
        key = ALIASES.get(label, label)
        if key not in allowed or not raw or len(raw) > 100:
            continue
        if key in ("사건번호", "접수번호"):
            if not re.fullmatch(r"(?=.*[0-9])[0-9A-Za-z가-힣._-]{3,60}", raw):
                raise ValueError("문서 번호를 읽지 못했습니다. 원본을 확인하세요.")
            refs.add(raw)
            continue
        try:
            value = normalize(key, raw)
            if values.setdefault(key, value) != value:
                uncertain.add(key)
        except ValueError:
            uncertain.add(key)
    if len(refs) > 1:
        raise ValueError("문서 번호가 여러 개입니다. 한 사건씩 등록하세요.")
    plan, status = parse_plan(text) if kind == "rehab" else ({}, "")
    names = {"개시결정일": "개시 결정일", "면책결정일": "면책 결정일", "결정내용": "결정 내용",
             "월상환금": "월 상환금", "상환기간": "상환 기간", "조정금액": "조정 금액", "첫납입일": "첫 납입일"}
    summary = {names.get(k, k): v for k, v in values.items() if k not in uncertain}
    if not plan and not summary:
        raise ValueError("핵심 항목을 찾지 못했습니다. 원본의 글자와 항목명을 확인하세요.")
    if summary:
        plan["summary"] = summary
    if uncertain:
        status = "원본 확인 필요 · " + ", ".join(sorted(uncertain))
    elif not status.startswith("서로 다른"):
        status = "자동 인식 · 원본 확인 필요"
    return next(iter(refs), ""), plan, status
