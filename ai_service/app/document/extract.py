"""STEP 21 · 고정된 임시 경로에서 페이지별 텍스트를 읽습니다."""
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from PIL import Image, ImageOps

from .service import LABELS

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 20


def command(*args):
    result = subprocess.run(args, capture_output=True, check=True, timeout=25,
                            env={**os.environ, "LC_ALL": "C", "OMP_THREAD_LIMIT": "2"})
    return result.stdout.decode("utf-8", errors="replace").strip()


def clean_spacing(text):
    # OCR이 한글을 한 글자씩 띄운 경우에도 원문 숫자는 그대로 둔다.
    lines = []
    for line in text.splitlines():
        line = line.strip()
        for label in ("변제계획서", *LABELS):
            pattern = r"^" + r"\s*".join(label.replace(" ", "")) + r"(?=\s|[:：]|$)"
            line = re.sub(pattern, label, line)
        if line.startswith("사건번호"):
            line = re.sub(r"([0-9]{4}) *개 *회 *([0-9]+)", r"\1개회\2", line)
        lines.append(line)
    return "\n".join(lines)


def ocr(path):
    languages = command("tesseract", "--list-langs").splitlines()
    if not {"kor", "eng"}.issubset(languages):
        raise FileNotFoundError("OCR language")
    return command("tesseract", path, "stdout", "-l", "kor+eng", "--psm", "6")


def read_pdf(path, force):
    info = command("pdfinfo", path)
    count = re.search(r"(?m)^Pages:\s+(\d+)", info)
    if not count or not 1 <= int(count[1]) <= MAX_PAGES:
        raise ValueError("PDF는 1~20쪽까지 지원합니다.")
    for number in range(1, int(count[1]) + 1):
        page = ["-f", str(number), "-l", str(number)]
        text = "" if force else command("pdftotext", *page, "-layout", path, "-")
        if re.search("[가-힣]{2}", text):
            yield "PDF", text
        else:
            prefix = path.parent / "page"
            command("pdftoppm", *page, "-singlefile", "-scale-to", "2300", "-png", path, prefix)
            yield "OCR", ocr(prefix.with_suffix(".png"))


def read_image(path):
    with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as image:
        if image.width * image.height > 20000000 or getattr(image, "n_frames", 1) != 1:
            raise ValueError("2천만 화소 이하의 단일 사진을 선택하세요.")
        output = path.parent / "photo.png"
        image = ImageOps.exif_transpose(image)
        image.thumbnail((3000, 3000))
        image.convert("RGB").save(output)
    yield "OCR", ocr(output)


def extract(data, force=False):
    start = monotonic()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "input"
        path.write_bytes(data)
        if data.startswith(b"%PDF-"):
            kind = "pdf"
            pages = read_pdf(path, force)
        elif data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
            kind = "png" if data.startswith(b"\x89PNG") else "jpg"
            pages = read_image(path)
        elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            kind = "webp"
            pages = read_image(path)
        else:
            raise ValueError("PDF, JPG, PNG, WEBP 파일만 지원합니다.")
        parts, methods = [], []
        for method, text in pages:
            if monotonic() - start > 120:
                raise TimeoutError
            methods.append(method)
            parts.append(clean_spacing(text.strip()))
            if sum(map(len, parts)) + 2 * (len(parts) - 1) > 30000:
                raise ValueError("추출문이 30,000자를 넘습니다. 필요한 쪽만 분리하세요.")
        if not any(parts):
            raise ValueError("읽을 수 있는 문자가 없습니다. 문서 방향과 선명도를 확인하세요.")
        return {"kind": kind, "text": "\n\n".join(parts), "methods": methods,
                "empty_pages": [i for i, part in enumerate(parts, 1) if not part]}
