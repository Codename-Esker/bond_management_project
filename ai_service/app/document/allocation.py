"""채권자별 실습 표 또는 항목 묶음에서 단일 채권만 선택한다."""
import re

from .service import TITLES, read_value

KIND = "당사 채권 배정"
KEYS = ("채권자명", "채권번호", "원금", "이자", "월 변제금", "변제횟수", "총 배정액")
LABELS = {key.replace(" ", ""): key for key in KEYS}
LABELS.update({"월배정액": "월 변제금", "총배정예정액": "총 배정액"})
FORMAT = "표의 열 또는 항목 경계를 확인하세요. 채권자별로 한 줄씩 구분해 주세요."


def compact(text):
    return "".join(text.split())


def table_rows(lines):
    header = lines[0][1]
    separator = r"\|" if "|" in header else r"\t" if "\t" in header else r" {2,}"
    columns = [LABELS.get(compact(k)) for k in re.split(separator, header)]
    if None in columns or len(set(columns)) != len(columns) or not {"채권자명", "채권번호"} <= set(columns):
        raise ValueError(FORMAT)
    for index, line in lines[1:]:
        cells = re.split(separator, line)
        if len(cells) != len(columns):
            raise ValueError(f"{index}행 · {FORMAT}")
        yield index, dict(zip(columns, (cell.strip() for cell in cells))), header + "\n" + line


def blocks(lines):
    row, source = {}, []
    start = 0
    for index, line in lines:
        match = re.fullmatch(r"([^:：]+?)\s*[:：]\s*(.*)", line)
        if not match:
            match = re.fullmatch(r"(채권자명|채권번호|원금|이자|월 *변제금|월 *배정액|변제횟수|총 *배정액)\s+(.+)", line)
        key = LABELS.get(compact(match[1])) if match else None
        if key == "채권자명":
            if row:
                yield start, row, "\n".join(source)
            start, row, source = index, {}, []
        if not key or key in row or (not row and key != "채권자명"):
            raise ValueError(f"{index}행 · {FORMAT}")
        row[key] = match[2].strip()
        source.append(line)
    if row:
        yield start, row, "\n".join(source)


def select_creditor(text, company, number=""):
    lines = [(i, line.strip()) for i, line in enumerate(text.splitlines(), 1) if line.strip()]
    titles = [TITLES[compact(line)] for _, line in lines if compact(line) in TITLES]
    cases = [line for _, line in lines if compact(line).startswith("사건번호")]
    if titles not in (["채권자 목록"], ["변제계획서"]) or len(cases) > 1:
        raise ValueError("채권자 목록 또는 변제계획서 한 건만 입력하세요.")
    start = next((i for i, (_, line) in enumerate(lines)
                  if "채권자명" in compact(line)), None)
    if start is None:
        raise ValueError("채권자명 항목을 찾지 못했습니다.")
    body = lines[start:]
    first = body[0][1]
    is_table = "|" in first or "\t" in first or "채권번호" in compact(first)
    records = list(table_rows(body) if is_table else blocks(body))
    if not records:
        raise ValueError("채권자 내역을 확인하세요.")
    seen, matches = set(), []
    for index, row, source in records:
        name, code = compact(row.get("채권자명", "")), row.get("채권번호", "")
        if name in {"", "-", "미확인"} or len(row["채권자명"]) > 120 or not re.fullmatch(r"[0-9A-Za-z가-힣._-]{1,40}", code) or code in {"-", "."}:
            raise ValueError(f"{index}행 · 채권자명과 채권번호를 확인하세요.")
        if code in seen:
            raise ValueError("중복 채권번호가 있어 자동 선택을 중지했습니다.")
        seen.add(code)
        if name == compact(company) and (not number or code == number):
            matches.append((index, row, source))
    if not matches:
        raise ValueError("일치하는 채권이 없습니다. 회사명과 채권번호를 확인하세요.")
    if len(matches) != 1:
        codes = ", ".join(row["채권번호"] for _, row, _ in matches[:10])
        raise ValueError(f"같은 회사에 여러 건이 있습니다. 채권번호를 입력하세요 ({codes}).")
    index, row, source = matches[0]
    fields = {key: read_value(key, row.get(key, "")) for key in KEYS}
    monthly, count, total = (fields[k] for k in ("월 변제금", "변제횟수", "총 배정액"))
    check = "확인 필요"
    if monthly and count and total:
        check = "일치" if monthly * count == total else "불일치"
    return {"status": "REVIEW_REQUIRED", "document_type": KIND, "fields": fields,
            "missing": [key for key, value in fields.items() if value is None],
            "amount_check": check, "source": source, "line": index, "count": len(records)}
