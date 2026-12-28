"""실행 중인 워커 안에서 직접 확인합니다. STEP 36 이미지에서도 실행됩니다."""
import os
import socket
import sys

from redis import Redis
from config import worker_probe
from config.celery import app, broker

role = sys.argv[1]
host = socket.gethostname()
prefix = {"business": "bond-pg-worker-", "practice": "bond-worker-"}[role]
if not host.startswith(prefix) or broker != "redis://bond-redis:6379/0":
    sys.exit("워커 대상 또는 Redis 주소 불일치")
name = "bond@" + host
reply = app.control.inspect(destination=[name], timeout=5).ping() or {}
if reply.get(name, {}).get("ok") != "pong":
    sys.exit(f"{role} 워커 개별 응답 없음")

legacy = not hasattr(worker_probe, "pong_key")
if not legacy and os.environ.get("BOND_WORKER_ROLE") != role:
    sys.exit("워커 역할 설정 불일치")
store = Redis.from_url(broker, socket_connect_timeout=1, socket_timeout=1)
key = f"bond:monitor:worker:{role}:legacy-node"
if legacy:
    # 주소만 등록합니다. 이후 매 수집마다 이 Pod의 응답이 있어야 호환 상태입니다.
    store.set(key, name)
elif store.exists(key):
    store.delete(key)  # 신버전 전환 후 이전 Pod 주소로 재시도하지 않습니다.
print(role, name, "STEP 36 호환 응답" if legacy else "역할별 응답 확인")
