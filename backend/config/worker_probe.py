"""Docker의 기존 키를 유지하고 Kubernetes 워커는 역할별로 응답을 기록한다."""
import os
from socket import gethostname

from redis import Redis
from .celery import app, broker

PONG_KEY = "bond:monitor:worker:pong"
PONG_TTL = 75


def pong_key(role):
    if role == "compose":
        return PONG_KEY
    if role not in ("business", "practice"):
        raise ValueError("Unknown BOND_WORKER_ROLE")
    return f"bond:monitor:worker:{role}:pong"


def check():
    key = pong_key(os.environ.get("BOND_WORKER_ROLE", "compose"))
    name = "bond@" + gethostname()
    replies = app.control.inspect(destination=[name], timeout=4).ping() or {}
    if replies.get(name, {}).get("ok") != "pong":
        raise SystemExit("Worker ping failed")
    store = Redis.from_url(broker, socket_connect_timeout=1, socket_timeout=1)
    store.set(key, "1", ex=PONG_TTL)
    print("pong")


if __name__ == "__main__":
    check()
