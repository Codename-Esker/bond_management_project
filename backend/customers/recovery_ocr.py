"""신용회복 이미지에서 필수값이 누락된 경우만 크기 조정 전 이미지를 다시 읽는다."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image, ImageOps

from .case_summary import summarize
from .plan_reader import ocr


def read_original(data):
    with Image.open(BytesIO(data)) as image, TemporaryDirectory() as folder:
        path = Path(folder) / "original.png"
        ImageOps.exif_transpose(image).convert("RGB").save(path)
        return ocr(path)


def candidate(text):
    try:
        number, plan, status = summarize(text, "recovery")
    except ValueError as error:
        if "핵심 항목" not in str(error):
            raise
        return {}, False
    values = dict(plan.get("summary", {}))
    if number:
        values["접수번호"] = number
    complete = all(values.get(key) for key in ("접수번호", "확정일", "조정 금액", "월 상환금", "상환 기간"))
    if "납입일" in "".join(text.split()) and not values.get("첫 납입일"):
        complete = False
    return values, complete and status.startswith("자동 인식")


def retry_if_incomplete(data, text):
    first, complete = candidate(text)
    if complete:
        return text
    retry = read_original(data)
    second, complete = candidate(retry)
    for key in first.keys() & second.keys():
        if first[key] != second[key]:
            raise ValueError(f"OCR 판독 결과가 다릅니다 · {key}. 원본을 확인하세요.")
    if complete and first.keys() <= second.keys():
        return retry
    return text


def period_line(text):
    lines = [(i, "".join(line.split())[4:].lstrip(":：|"))
             for i, line in enumerate(text.splitlines())
             if "".join(line.split()).startswith("상환기간")]
    if len(lines) > 1:
        raise ValueError("상환기간이 여러 줄에 표시되어 자동 교체를 중단했습니다.")
    return lines[0] if lines else (None, "")


def read_korean_period(data):
    # 한국어와 영어를 함께 인식할 때 단위가 깨지는 경우 한국어만 사용한다.
    from .plan_reader import run
    with Image.open(BytesIO(data)) as image, TemporaryDirectory() as folder:
        path = Path(folder) / "korean.png"
        ImageOps.exif_transpose(image).convert("L").save(path)
        text = run("tesseract", str(path), "stdout", "-l", "kor", "--psm", "6")
        return period_line(text)[1]


def repair_period(data, text, entered="", confirmed=False):
    import re
    index, raw = period_line(text)
    pattern = r"[1-9][0-9]{0,3}(?:개월|회|년)"
    entered = "".join(entered.split())
    if entered and (not confirmed or not re.fullmatch(pattern, entered)):
        raise ValueError("상환기간은 단위를 포함해 입력하고 원본 대조에 체크하세요.")
    if re.fullmatch(pattern, raw):
        if entered and raw != entered:
            raise ValueError("인식된 상환기간과 직접 입력한 값이 다릅니다.")
        return text, ""
    if index is None:
        return text, ""
    term = read_korean_period(data)
    if re.fullmatch(pattern, term):
        if entered and entered != term:
            raise ValueError("한국어 재인식 결과와 직접 입력한 상환기간이 다릅니다.")
        digits = re.findall(r"[0-9]+", raw)
        if digits and digits != re.findall(r"[0-9]+", term) and not entered:
            raise ValueError("상환기간 숫자가 다르게 읽혔습니다. 원본을 확인하고 상환기간을 직접 입력하세요.")
        source = "담당자 확인" if entered else "한국어 재인식"
    elif entered:
        term, source = entered, "담당자 입력"
    else:
        raise ValueError("상환기간 판독 실패 · 아래 ‘상환기간 직접 확인’에서 단위와 함께 입력하세요.")
    lines = text.splitlines()
    lines[index] = "상환기간 " + term
    return "\n".join(lines), source
