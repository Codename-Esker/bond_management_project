"""Docker의 기존 키를 유지하고 Kubernetes 워커는 역할별로 응답을 기록한다."""
import os
import re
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


def legacy_pong(store, role):
    """구버전으로 확인된 Pod에만 직접 질의합니다. 공용 pong은 사용하지 않습니다."""
    node = store.get(f"bond:monitor:worker:{role}:legacy-node")
    if not node:
        return False
    prefix = {"business": "bond-pg-worker", "practice": "bond-worker"}[role]
    name = node.decode("ascii", errors="replace")
    if not re.fullmatch(rf"bond@{prefix}-[a-z0-9]+-[a-z0-9]+", name):
        raise ValueError("Invalid legacy worker address")
    replies = app.control.inspect(destination=[name], timeout=0.8).ping() or {}
    return replies.get(name, {}).get("ok") == "pong"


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
