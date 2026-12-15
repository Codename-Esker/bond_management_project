from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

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
    return {"status": "ok", "mode": "rules", "model_loaded": False}


@app.post("/document/analyze")
def document(data: Document):
    return analyze_document(data.text)


@app.post("/manual/search")
def manual(data: Question):
    return search_manual(data.question)
