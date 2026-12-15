"""한 줄에 한 항목인 변제계획서 실습 텍스트만 처리한다."""
import re

MONEY = r"([1-9][0-9]{0,11}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3}) *원"
FIELDS = {
    "사건번호": r"([0-9]{4}개회[0-9]{1,10})",
    "월 변제금": MONEY,
    "변제횟수": r"([1-9][0-9]{0,2}) *회",
    "총 변제예정액": MONEY,
    "당사 배정액": MONEY,
}


def analyze_document(text):
    lines = [line.strip() for line in text.splitlines()]
    if "변제계획서" not in lines:
        return {"status": "UNSUPPORTED", "message": "변제계획서 제목을 확인하세요."}

    values, evidence = {}, {}
    for label, pattern in FIELDS.items():
        values[label] = None
        rows = [line for line in lines if line.startswith(label)]
        if len(rows) != 1:
            continue
        match = re.fullmatch(label + r"(?: *[:：] *| +)" + pattern, rows[0])
        if match:
            raw = match.group(1)
            values[label] = raw if label == "사건번호" else int(raw.replace(",", ""))
            evidence[label] = rows[0]

    monthly, count, total = (values[k] for k in ("월 변제금", "변제횟수", "총 변제예정액"))
    check = "확인 필요"
    if monthly and count and total:
        check = "일치" if monthly * count == total else "불일치"
    return {
        "status": "REVIEW_REQUIRED",
        "fields": values,
        "evidence": evidence,
        "missing": [key for key, value in values.items() if value is None],
        "amount_check": check,
    }
