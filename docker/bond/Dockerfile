FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils tesseract-ocr tesseract-ocr-kor tesseract-ocr-eng libgomp1 tzdata \
    && rm -rf /var/lib/apt/lists/* && tesseract --list-langs | grep -qx kor

FROM base AS web
WORKDIR /project/backend
COPY web.txt /deps/web.txt
RUN pip install --no-cache-dir -r /deps/web.txt && pip check
CMD ["python","manage.py","runserver","0.0.0.0:8010","--noreload"]

FROM base AS ai
WORKDIR /project/ai_service
COPY ai.txt /deps/ai.txt
RUN pip install --no-cache-dir -r /deps/ai.txt && pip check
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8020","--workers","1"]

FROM ai AS gpu
COPY gpu.txt /deps/gpu.txt
RUN pip install --no-cache-dir --retries 5 --timeout 180 -r /deps/gpu.txt && pip check
