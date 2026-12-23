"""가상 작업 한 건의 전송과 실행을 확인합니다."""
from socket import gethostname
from uuid import uuid4

from redis import Redis
from config.celery import app, broker

if broker != "redis://bond-redis:6379/0":
    raise SystemExit("실습용 Redis 주소를 확인하세요.")

store = Redis.from_url(broker, socket_connect_timeout=3, socket_timeout=20)


@app.task(name="bond36.probe", bind=True)
def probe(self, number):
    key = "bond36:reply:" + self.request.id
    with store.pipeline() as pipe:
        pipe.rpush(key, f"{gethostname()} {number * 2}")
        pipe.expire(key, 60)
        pipe.execute()


def check():
    if not store.ping():
        raise SystemExit("Redis 응답 없음")
    print("Redis PONG", flush=True)
    task_id = uuid4().hex
    app.send_task("bond36.probe", args=[21], task_id=task_id,
                  queue="bond36_probe", expires=30, ignore_result=True)
    reply = store.blpop("bond36:reply:" + task_id, timeout=15)
    if not reply:
        raise SystemExit("15초 이내 결과 없음 · 워커 로그를 확인하세요.")
    worker, result = reply[1].decode().split()
    if not worker.startswith("bond-worker-") or result != "42":
        raise SystemExit("실습 결과 불일치")
    print(f"작업 {task_id} · {worker} · 21 × 2 = {result} · PASS")


if __name__ == "__main__":
    check()
