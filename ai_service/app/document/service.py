"""제목과 항목이 독립된 줄에 있는 실습 문서를 분류하고 대조한다."""
import re
from datetime import date

PLAN = "변제계획서"
RECOVERY = "신용회복"
TYPES = {
    RECOVERY: ("접수번호", "확정일", "조정금액", "월 상환금", "상환기간", "최초 납입일", "접수일", "조정유형"),
    PLAN: ("사건번호", "월 변제금", "변제횟수", "총 변제예정액", "당사 배정액"),
    "개인회생 개시결정문": ("사건번호", "법원명", "개시결정일", "신고기간"),
    "개인회생 인가결정문": ("사건번호", "법원명", "인가일", "결정 내용"),
    "채권자 목록": ("사건번호", "채권자명", "채권번호", "원금", "이자"),
    "파산선고 결정문": ("사건번호", "법원명", "선고일", "결정 내용"),
    "지급명령": ("사건번호", "법원명", "청구금액", "원금", "이자"),
    "가압류 결정문": ("사건번호", "법원명", "결정일", "청구금액", "대상 재산"),
}
TITLES = {name.replace(" ", ""): name for name in TYPES}
TITLES.update({"개인회생절차개시결정": "개인회생 개시결정문", "변제계획인가결정": "개인회생 인가결정문",
               "개인회생채권자목록": "채권자 목록", "파산선고결정": "파산선고 결정문",
               "지급명령결정문": "지급명령", "가압류결정": "가압류 결정문"})
TITLES.update(dict.fromkeys(("신용회복위원회", "채무조정확정통지서", "신용회복확정통지서"), RECOVERY))
ALIASES = {
    "확정일": ("채무조정확정일",), "조정금액": ("채무조정금액",), "조정유형": ("채무조정유형",),
    "월 상환금": ("월납입금", "월상환액", "월납입액"), "최초 납입일": ("첫납입일",),
    "법원명": ("법원",), "선고일": ("파산선고일",), "인가일": ("인가결정일",),
}
MONEY = {"월 상환금", "조정금액", "총 배정액", "월 변제금", "총 변제예정액", "당사 배정액", "청구금액", "원금", "이자"}
DATES = {"접수일", "확정일", "최초 납입일", "개시결정일", "인가일", "선고일", "결정일"}
CASE = r"[0-9]{4}[가-힣]{1,5}[0-9]{1,10}"
LABELS = {key for keys in TYPES.values() for key in keys}


def read_value(key, raw):
    if key == "접수번호":
        raw = "".join(raw.split())
        return raw if re.fullmatch(r"(?=.*[0-9])[0-9A-Za-z가-힣._-]{3,60}", raw) else None
    if key in ("상환기간", "변제기간"):
        raw = "".join(raw.split())
        return raw if re.fullmatch(r"[1-9][0-9]{0,3}(?:개월|회|년)", raw) else None
    if key in MONEY:
        match = re.fullmatch(r"(0|[1-9][0-9]{0,11}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3}) *원", raw)
        if match:
            amount = int(match[1].replace(",", ""))
            return amount if amount or key == "이자" else None
        return None
    if key == "변제횟수":
        match = re.fullmatch(r"([1-9][0-9]{0,2}) *회", raw)
        return int(match[1]) if match else None
    if key == "사건번호":
        compact = "".join(raw.split())
        return compact if re.fullmatch(CASE, compact) else None
    if key in DATES:
        match = re.fullmatch(r"([0-9]{4})[./년-] *([0-9]{1,2})[./월-] *([0-9]{1,2})[일.]?", raw)
        if match:
            try:
                return date(*map(int, match.groups())).isoformat()
            except ValueError:
                pass
        return None
    return raw if 0 < len(raw) <= 120 else None


def analyze_document(text):
    lines = [line.strip() for line in text.splitlines()]
    titles = [TITLES[k] for line in lines if (k := "".join(line.split())) in TITLES]
    if not titles:
        return {"status": "UNSUPPORTED", "message": "지원하는 문서 제목이 한 줄로 있는지 확인하세요."}
    if len(titles) != 1:
        return {"status": "AMBIGUOUS", "message": "제목이 여러 개입니다. 한 문서씩 분리해 주세요."}
    kind = titles[0]
    if kind in (PLAN, "채권자 목록"):
        names = ["".join(line.split()) for line in lines if "채권자명" in "".join(line.split())]
        if (kind == PLAN and names) or len(names) > 1 or any("채권번호" in line for line in names):
            return {"status": "AMBIGUOUS", "message": "당사 채권 찾기를 켜고 회사명을 입력하세요."}
    values, evidence = {}, {}
    labels = TYPES[kind]
    if kind == PLAN and any("변제기간" in "".join(line.split()) for line in lines):
        labels += ("변제기간",)
    for label in labels:
        names = (label, *ALIASES.get(label, ()))
        keys = [r"\s*".join(name.replace(" ", "")) for name in names]
        pattern = "(?:" + "|".join(keys) + r")(?:\s*[:：]\s*|\s+)(.+)"
        rows = [(line, m[1]) for line in lines if (m := re.fullmatch(pattern, line))]
        if len(rows) > 1 and (label == "사건번호" or kind in ("채권자 목록", RECOVERY)):
            return {"status": "AMBIGUOUS", "message": "사건 또는 채권자 항목이 반복됩니다. 한 건씩 분리해 주세요."}
        values[label] = read_value(label, rows[0][1]) if len(rows) == 1 else None
        if values[label] is not None:
            evidence[label] = rows[0][0]

    check = None
    if kind == PLAN:
        monthly, count, total = (values[k] for k in ("월 변제금", "변제횟수", "총 변제예정액"))
        check = "확인 필요"
        if monthly and count and total:
            check = "일치" if monthly * count == total else "불일치"
    return {"status": "REVIEW_REQUIRED", "document_type": kind, "fields": values,
            "evidence": evidence, "missing": [k for k, v in values.items() if v is None],
            "amount_check": check}
