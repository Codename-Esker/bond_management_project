from django.core.exceptions import ObjectDoesNotExist

from config.celery import app
from .ai_client import call_ai
from .job_log import job_id, log
from .scan_jobs import job_key, transition, worker_scan


def compare_original(original):
    extracted = call_ai("/document/extract", bytes(original))
    text = extracted.get("text", "").strip()
    if not text or extracted.get("empty_pages"):
        return "REVIEW", "읽지 못한 부분이 있습니다. 원본과 OCR 결과를 확인하세요."
    if len(text) > 4000:
        return "REVIEW", "원문이 4,000자를 넘습니다. 비교할 부분을 직접 선택하세요."
    result = call_ai("/document/compare", {"text": text})
    rules = result.get("rules", {})
    fields = rules.get("fields")
    ai = result.get("ai")
    if not fields or not isinstance(ai, dict):
        return "REVIEW", "AI 비교 미완료 · 문서 형식과 모델 상태를 확인하세요."
    # 필드 이름과 개수만 남깁니다. 문서 번호와 금액은 반환하지 않습니다.
    check = [name for name, value in fields.items() if value is None or ai.get(name) != value]
    if rules.get("amount_check") in ("불일치", "확인 필요"):
        check.append("총액 검산")
    if check:
        return "REVIEW", "원본 확인 필요 · " + ", ".join(check)
    return "DONE", f"규칙과 Qwen이 {len(fields)}개 항목에서 일치했습니다. 승인 전 원본을 확인하세요."


@app.task(bind=True, name="bond.compare_scan", time_limit=360, soft_time_limit=340)
def compare_scan(self, user_id, loan_id, scan_id):
    key = job_key(user_id, loan_id, scan_id)
    job = self.request.id
    token = job_id.set(job)
    try:
        if not transition(key, job, "RUNNING"):
            return
        log.info("worker_start job_id=%s", job)
        try:
            scan = worker_scan(user_id, loan_id, scan_id).only("original").get()
            status, message = compare_original(scan.original)
            if not worker_scan(user_id, loan_id, scan_id).exists():
                raise ObjectDoesNotExist
        except ObjectDoesNotExist:
            status, message = "FAILED", "담당 권한 또는 원본이 변경되었습니다."
        except Exception as exc:
            log.error("worker_error job_id=%s error_type=%s", job, type(exc).__name__)
            status, message = "FAILED", "분석을 완료하지 못했습니다. 서버 상태를 확인하고 다시 시도하세요."
        if transition(key, job, status, message):
            log.info("worker_end job_id=%s status=%s", job, status)
    finally:
        job_id.reset(token)
