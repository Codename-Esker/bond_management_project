"""기존 Docker 점검에서 단일 워커의 최근 pong만 Redis에 표시한다."""
from socket import gethostname

from redis import Redis
from .celery import app, broker

PONG_KEY = "bond:monitor:worker:pong"
PONG_TTL = 75


def check():
    name = "bond@" + gethostname()
    replies = app.control.inspect(destination=[name], timeout=4).ping() or {}
    if replies.get(name, {}).get("ok") != "pong":
        raise SystemExit("Worker ping failed")
    store = Redis.from_url(broker, socket_connect_timeout=1, socket_timeout=1)
    store.set(PONG_KEY, "1", ex=PONG_TTL)
    print("pong")


if __name__ == "__main__":
    check()
