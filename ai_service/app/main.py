import subprocess
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from PIL import Image
from starlette.concurrency import run_in_threadpool

from .document.allocation import select_creditor
from .document.compare import compare_document, compare_fields
from .document.extract import MAX_BYTES, extract
from .model_loader import ModelError, model_loaded
from .document.service import analyze_document
from .manual.service import search_manual
from .job_log import trace_request
from .metrics import metrics

app = FastAPI(title="채권관리 업무 지원 · 실습")
app.middleware("http")(trace_request)
app.add_api_route("/metrics", metrics, methods=["GET"], include_in_schema=False)


class Document(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=30000)


class Question(BaseModel):
    ai: bool = False
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=300)


@app.get("/", include_in_schema=False)
def demo():
    return FileResponse(Path(__file__).with_name("demo.html"))


@app.get("/health")
def health():
    return {"status": "ok", "mode": "rules+local", "model_loaded": model_loaded()}


@app.post("/document/analyze")
def document(data: Document):
    return analyze_document(data.text)


@app.post("/manual/search")
def manual(data: Question):
    return search_manual(data.question, data.ai)


class ShortDocument(Document):
    text: str = Field(min_length=1, max_length=4000)


@app.post("/document/compare")
def compare(data: ShortDocument):
    try:
        return compare_document(data.text)
    except ModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/document/extract")
async def upload(request: Request, force_ocr: bool = False):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "10MB 이하 파일을 선택하세요.")
        data.extend(chunk)
    try:
        return await run_in_threadpool(extract, data, force_ocr)
    except FileNotFoundError as exc:
        raise HTTPException(503, "Poppler와 Tesseract 한국어·영어 팩 설치를 확인하세요.") from exc
    except (subprocess.TimeoutExpired, TimeoutError) as exc:
        raise HTTPException(408, "처리 시간이 초과됐습니다. 페이지를 나눠 주세요.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (subprocess.CalledProcessError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise HTTPException(422, "파일 손상, PDF 암호 설정 또는 이미지 크기를 확인하세요.") from exc


class Allocation(Document):
    company: str = Field(min_length=1, max_length=120)
    number: str = Field(default="", max_length=40)
    ai: bool = False


@app.post("/document/allocation")
def allocation(data: Allocation):
    try:
        rules = select_creditor(data.text, data.company, data.number)
    except ValueError as exc:
        return {"status": "REVIEW_REQUIRED", "message": str(exc)}
    if not data.ai:
        return rules
    if len(rules["source"]) > 4000:
        raise HTTPException(422, "선택한 채권 원문은 4,000자 이내로 입력하세요.")
    try:
        return compare_fields(rules, rules["source"])
    except ModelError as exc:
        raise HTTPException(503, detail=str(exc)) from exc
