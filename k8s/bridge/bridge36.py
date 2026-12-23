"""가상 질문으로 큐, 공유 DB, 기존 AI 클라이언트를 함께 확인합니다."""
from socket import gethostname
from time import monotonic
from uuid import uuid4

from redis import Redis
from config.celery import app, broker


def marker():
    from django.db import connection
    if connection.vendor != "postgresql" or connection.settings_dict["HOST"] != "bond-pg36":
        raise RuntimeError("실습 PostgreSQL 확인 필요")
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), marker FROM step36_probe WHERE id=1")
        row = cursor.fetchone()
    if not row or row[0] != "bond_lab":
        raise RuntimeError("STEP 36-5 DB 표식 확인 필요")
    return str(row[1])


def store():
    if broker != "redis://bond-redis:6379/0":
        raise RuntimeError("실습 Redis 설정 확인 필요")
    return Redis.from_url(broker, socket_connect_timeout=3, socket_timeout=185)


@app.task(name="bond36.manual_check", bind=True, ignore_result=True)
def manual_check(self):
    from customers.ai_client import call_ai
    from customers.job_log import job_id
    token = job_id.set(self.request.id)
    key = "bridge36:" + self.request.id
    result = "ERROR"
    try:
        db = marker()
        answer = call_ai("/manual/search", {"question": "신용회복 서류를 어떻게 교체하나요?", "ai": True})
        hits = answer.get("results") or []
        if answer.get("mode") == "ai" and hits and hits[0].get("id") == "M09":
            result = f"{gethostname()} {db} M09"
        else:
            result = "AI_MISMATCH"
    finally:
        job_id.reset(token)
        with store().pipeline() as pipe:
            pipe.rpush(key, result)
            pipe.expire(key, 90)
            pipe.execute()


def check():
    import django
    django.setup()
    db = marker()
    client = store()
    client.ping()
    job = uuid4().hex
    print(f"PostgreSQL bond_lab · Redis PONG · job_id={job}", flush=True)
    start = monotonic()
    app.send_task("bond36.manual_check", task_id=job, expires=175, retry=False, ignore_result=True)
    reply = client.blpop("bridge36:" + job, timeout=180)
    if not reply:
        raise SystemExit("시간 초과 · 워커 로그 확인")
    parts = reply[1].decode().split()
    if len(parts) != 3 or not parts[0].startswith("bond-pg-worker-") or parts[1:] != [db, "M09"]:
        raise SystemExit("DB 표식 또는 Qwen 결과 불일치 · 워커와 AI 로그 확인")
    print(f"PASS · {parts[0]} · DB 표식 일치 · mode=ai · M09 · 왕복 {monotonic()-start:.2f}초")


if __name__ == "__main__":
    check()
