import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps


def run(*args):
    result = subprocess.run(args, capture_output=True, timeout=25, check=True)
    return result.stdout.decode("utf-8", errors="replace")


def ocr(path):
    if "kor" not in run("tesseract", "--list-langs").splitlines():
        raise OSError("한국어 인식 모델이 없습니다.")
    return run("tesseract", str(path), "stdout", "-l", "kor+eng", "--psm", "6")


def read_pages(path, pdf):
    if not pdf:
        with Image.open(path) as image:
            if image.width * image.height > 20000000 or getattr(image, "n_frames", 1) != 1:
                raise OSError("이미지 크기 초과")
            page = ImageOps.exif_transpose(image).convert("L")
            prepared = path.with_suffix(".png")
            scale = min(2, 2560 / max(page.size))
            page.resize(tuple(max(1, round(n * scale)) for n in page.size)).save(prepared)
            text = ocr(prepared)
            # 작은 캡처에서 번호 항목이 안 보이면 확대해서 한 번 더 읽는다.
            if max(page.size) <= 1280 and not re.search(r"(사건|접수)번호", re.sub(r"\s+", "", text)):
                page.resize(tuple(round(n * 2.5) for n in page.size)).save(prepared)
                retry = ocr(prepared)
                if re.search(r"(사건|접수)번호", re.sub(r"\s+", "", retry)):
                    return retry
            return text
    info = run("pdfinfo", str(path))
    match = re.search(r"(?m)^Pages:\s+(\d+)", info)
    if not match:
        raise OSError("PDF 정보 없음")
    pages = int(match[1])
    if pages > 20:
        raise ValueError("20쪽을 초과해 자동 인식을 생략했습니다.")
    parts = []
    for page in range(1, pages + 1):
        number = str(page)
        text = run("pdftotext", "-f", number, "-l", number, "-layout", str(path), "-")
        if not re.search("[가-힣]{2}", text):
            prefix = path.parent / "page"
            run("pdftoppm", "-f", number, "-l", number, "-singlefile", "-scale-to", "2300",
                "-png", str(path), str(prefix))
            text = ocr(str(prefix) + ".png")
        parts.append(text)
    return "\n".join(parts)


def read_document(data, pdf):
    with TemporaryDirectory() as folder:
        path = Path(folder) / "input"
        path.write_bytes(data)
        return read_pages(path, pdf)


def extract_plan(data, pdf):
    try:
        return parse_plan(read_document(data, pdf))
    except ValueError:
        return {}, "PDF 페이지를 확인하세요. 자동 인식은 최대 20쪽입니다."
    except (OSError, subprocess.SubprocessError, TypeError):
        return {}, "자동 인식 실패 · 원본, 한국어 OCR 설치 및 PDF 잠금을 확인하세요."


def parse_plan(text):
    # 명시적인 항목명이 있는 값만 사용합니다. 서로 다른 값이 여러 번 나오면 비웁니다.
    text = re.sub(r"[^\S\n]+", "", text)
    # 채권자별 배정표의 숫자가 전체 변제 조건으로 입력되지 않도록 한다.
    text = re.split(r"채권자명|채권번호", text, maxsplit=1)[0]
    plan = {}
    conflicts = []
    for key, label, unit in [
        ("monthly", r"(?:월변제금(?:액)?|월변제예정액|월평균변제예정\(?유보\)?액)", "원"),
        ("months", r"변제기간", "개월"),
        ("count", r"(?:변제횟수|총변제회차)", "회"),
        ("total", r"(?:총변제금(?:액)?|총변제예정액|변제예정액의총액)", "원"),
    ]:
        matches = re.findall(label + r"[:：]?\s*(?:금|₩)?([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s*" + unit, text)
        values = {int(v.replace(",", "")) for v in matches if len(v) < 24}
        if len(values) > 1:
            conflicts.append({"monthly": "월 변제금", "months": "변제기간", "count": "변제횟수", "total": "총 변제금"}[key])
        elif len(values) == 1:
            plan[key] = values.pop()
    if conflicts:
        return plan, "서로 다른 값 발견 · " + ", ".join(conflicts) + " 직접 확인 필요"
    return plan, "자동 인식 · 원본 대조 전" if plan else "인식 가능한 변제 항목 없음"
