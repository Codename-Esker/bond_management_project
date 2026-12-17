"""Django가 보낸 작업 ID를 AI 처리 로그에 연결합니다."""
import logging
import re
from contextvars import ContextVar
from time import perf_counter
from uuid import uuid4

from fastapi import Request

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("bond.ai")
job_id = ContextVar("job_id", default="offline")


async def trace_request(request: Request, call_next):
    if request.method != "POST":
        return await call_next(request)
    key = request.headers.get("X-Job-ID", "")
    if not re.fullmatch("[0-9a-f]{32}", key):
        key = uuid4().hex
    token = job_id.set(key)
    start = perf_counter()
    log.info("ai_start job_id=%s", key)
    try:
        response = await call_next(request)
        response.headers["X-Job-ID"] = key
        elapsed = (perf_counter() - start) * 1000
        if response.status_code >= 400:
            log.warning("ai_error job_id=%s http=%s total_ms=%.1f", key, response.status_code, elapsed)
        else:
            log.info("ai_done job_id=%s http=%s total_ms=%.1f", key, response.status_code, elapsed)
        return response
    except Exception as exc:
        log.error("ai_failure job_id=%s error_type=%s", key, type(exc).__name__)
        raise
    finally:
        job_id.reset(token)
