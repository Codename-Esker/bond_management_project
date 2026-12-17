"""작업 상태만 임시 보관합니다. 원문과 추출값은 저장하지 않습니다."""
import json
from time import time

from django.contrib.auth import get_user_model
from redis import Redis, WatchError

from config.celery import broker
from .access import assigned_loans
from .models import CaseScan

store = Redis.from_url(broker.rsplit("/", 1)[0] + "/1", decode_responses=True,
                       socket_connect_timeout=2, socket_timeout=3)
ACTIVE = ("QUEUED", "RUNNING")
RESULT_TTL = 900


def allowed_scans(user, loan_id, scan_id):
    return CaseScan.objects.filter(
        pk=scan_id, case__loan_id=loan_id, is_capture=False,
        case__loan__in=assigned_loans(user),
    ).exclude(original=b"")


def worker_scan(user_id, loan_id, scan_id):
    user = get_user_model().objects.get(pk=user_id, is_active=True)
    return allowed_scans(user, loan_id, scan_id)


def job_key(user_id, loan_id, scan_id):
    return f"scan32:{user_id}:{loan_id}:{scan_id}"


def current(key):
    return json.loads(store.get(key) or '{"status":"IDLE"}')


def transition(key, job, status, message=""):
    # 다른 탭의 중복 등록과 오래된 작업의 결과 덮어쓰기를 방지합니다.
    with store.pipeline() as pipe:
        for _ in range(3):
            try:
                pipe.watch(key)
                old = json.loads(pipe.get(key) or "{}")
                if status == "QUEUED":
                    if old.get("status") in ACTIVE:
                        return False
                elif old.get("job_id") != job or old.get("status") not in ACTIVE:
                    return False
                elif status == "RUNNING" and old["status"] != "QUEUED":
                    return False
                data = dict(job_id=job, status=status, message=message, updated=int(time()))
                pipe.multi()
                pipe.set(key, json.dumps(data), ex=600 if status in ACTIVE else RESULT_TTL)
                pipe.execute()
                return True
            except WatchError:
                continue
    raise WatchError("작업 상태 충돌")
