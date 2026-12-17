"""업무 요청 한 건에 임의 ID 하나를 부여합니다. 원문과 고객 식별자는 기록하지 않습니다."""
import logging
from contextvars import ContextVar
from functools import wraps
from time import perf_counter
from uuid import uuid4

log = logging.getLogger("bond.web")
job_id = ContextVar("job_id", default=None)


def trace_job(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.method != "POST":
            return view(request, *args, **kwargs)
        key = uuid4().hex
        token = job_id.set(key)
        start = perf_counter()
        log.info("job_start job_id=%s operation=%s", key, view.__name__)
        try:
            response = view(request, *args, **kwargs)
            response["X-Job-ID"] = key
            elapsed = (perf_counter() - start) * 1000
            log.info("job_end job_id=%s http=%s total_ms=%.1f", key, response.status_code, elapsed)
            return response
        except Exception as exc:
            log.error("job_error job_id=%s error_type=%s", key, type(exc).__name__)
            raise
        finally:
            job_id.reset(token)
    return wrapper
