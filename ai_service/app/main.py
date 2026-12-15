from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .document.compare import compare_document
from .model_loader import ModelError, model_loaded
from .document.service import analyze_document
from .manual.service import search_manual

app = FastAPI(title="채권관리 업무 지원 · 실습")


class Document(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    text: str = Field(min_length=1, max_length=30000)


class Question(BaseModel):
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
    return search_manual(data.question)


class ShortDocument(Document):
    text: str = Field(min_length=1, max_length=4000)


@app.post("/document/compare")
def compare(data: ShortDocument):
    try:
        return compare_document(data.text)
    except ModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
