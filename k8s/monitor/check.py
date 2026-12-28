import json
from urllib.parse import urlencode
from urllib.request import urlopen
from time import sleep

def query(expr):
    with urlopen("http://127.0.0.1:9090/api/v1/query?"+urlencode({"query":expr}), timeout=5) as r:
        return json.load(r)["data"]["result"]

jobs = ["django","fastapi","pipeline","prometheus","k8s-django","k8s-pipeline"]
for i in range(21):
    up = {r["metric"]["job"]:r["value"][1] for r in query("up")}
    if all(up.get(j)=="1" for j in jobs):
        break
    if i<20:
        sleep(2)
for job in jobs:
    print(job,up.get(job,"미수집"))
if not all(up.get(j)=="1" for j in jobs):
    raise SystemExit("수집 미확인 · 127.0.0.1:9090/targets 확인")
rows = query('{__name__=~"k8s_bond_.*",job=~"k8s-django|k8s-pipeline"}')
data = {(r["metric"]["__name__"],r["metric"].get("status","")):float(r["value"][1]) for r in rows}
def metric(name,status=""):
    key = ("k8s_bond_"+name,status)
    if key not in data:
        raise SystemExit("지표 누락 "+str(key))
    return data[key]
metric("process_cpu_seconds_total")
print("Kubernetes 요청",int(metric("scan_requests_total")))
for status in ("DONE","REVIEW","FAILED"):
    print(status,int(metric("scan_finished_total",status)))
if metric("queue_read_ok")!=1:
    raise SystemExit("Redis 조회 실패")
print("Redis 대기",int(metric("queue_depth")))
if ("k8s_bond_business_worker_recent_pong", "") not in data:
    raise SystemExit("업무 워커 전용 지표 누락 · STEP 37 배포 버전과 Redis 접근을 확인하세요.")
if metric("business_worker_recent_pong") != 1:
    raise SystemExit("업무 워커 75초 내 응답 없음")
for role, label in (("business", "업무"), ("practice", "실습")):
    pong = data.get((f"k8s_bond_{role}_worker_recent_pong", ""))
    legacy = data.get((f"k8s_bond_{role}_worker_legacy", ""))
    state = "지표 누락" if pong is None else "미응답" if not pong else "직접 응답 (구버전)" if legacy else "응답 확인"
    print(label, "워커", state)
for kind in ("wait","total"):
    name="scan_"+kind+"_seconds"
    n=metric(name+"_count")
    print(kind,round(1000*metric(name+"_sum")/n,2) if n else "미측정","ms")
print("PASS · 기존 4개 및 Kubernetes 2개 수집 확인")
