"""AI 추출값은 원문과 대조할 후보로만 표시합니다."""
import json
import re

from ..model_loader import infer
from .service import FIELDS, analyze_document


def make_prompt(text):
    return ("다음 문서에서 " + ", ".join(FIELDS) + " 항목만 JSON 객체로 출력하세요. "
            "사건번호는 문자열, 금액과 횟수는 단위와 쉼표 없는 정수로 씁니다. "
            "없는 값은 null입니다. 설명과 마크다운은 생략하세요.\n" + text)


def unique_keys(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("중복 항목")
    return dict(pairs)


def parse_answer(answer):
    fields = json.loads(answer, object_pairs_hook=unique_keys)
    if not isinstance(fields, dict) or fields.keys() != FIELDS.keys():
        raise ValueError("항목 구성 오류")
    for key, value in fields.items():
        if value is None:
            continue
        if key == "사건번호":
            if not isinstance(value, str) or not re.fullmatch(FIELDS[key], value):
                raise ValueError("사건번호 형식 오류")
        elif type(value) is not int or not 1 <= value <= (999 if key == "변제횟수" else 999999999999):
            raise ValueError("수치 형식 오류")
    return fields


def compare_document(text):
    rules = analyze_document(text)
    if "fields" not in rules:
        return rules
    answer, seconds, reused = infer(make_prompt(text))
    try:
        fields = parse_answer(answer)
    except ValueError:
        return {"status": "INVALID_OUTPUT", "rules": rules, "seconds": seconds,
                "reused": reused, "message": "AI 출력 형식 오류 · 규칙 결과만 표시합니다."}
    review = [key for key in FIELDS if fields[key] is None or fields[key] != rules["fields"][key]]
    return {"status": "REVIEW_REQUIRED", "rules": rules, "ai": fields,
            "review": review, "seconds": seconds, "reused": reused}
