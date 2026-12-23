"""WSL에서 실행. 같은 두 PDF를 각 워커 컨테이너의 비교 함수로 직접 처리한다."""
import hashlib
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import sys

DIGESTS = {'A': 'a018f28ff455d595716032c1846a5fba6e9aa1f74e40b1941d3051156fed335b', 'B': '9afc53160d9ae7a29c9ebde482ec04e26aa5fe34d0b3943acac363d807bef4b1'}
COMMANDS = {
    "Compose": ["docker","exec","-i","bond_step29-worker-1","python","-"],
    "K8s": ["kubectl","--kubeconfig",str(Path.home()/".kube/bond-dev.yaml"),
            "--context","kind-bond-dev","-n","bond","exec","-i","deployment/bond-pg-worker","--","python","-"],
}
RUN = """
import os, time, uuid, json
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from customers.job_log import job_id
from customers.tasks import compare_original, result_code
job = uuid.uuid4().hex
job_id.set(job)
start = time.perf_counter()
status, message = compare_original(pdf)
ms = (time.perf_counter()-start)*1000
code = result_code(status,message)
ok = (status,code)==("DONE","MATCH") if name=="A" else (
    (status,code)==("REVIEW","CHECK_ORIGINAL") and message=="원본 확인 필요 · 당사 배정액")
print("BENCH36 "+json.dumps([job,ms,status,code,ok]))
"""


def measure(env, name, pdf):
    src = f"pdf={pdf!r}\nname={name!r}\n"+RUN
    out = subprocess.check_output(COMMANDS[env], input=src, text=True, timeout=345,
                                  stderr=subprocess.PIPE)
    line = next((s for s in out.splitlines() if s.startswith("BENCH36 ")), None)
    if not line:
        raise SystemExit("결과 형식 확인 필요")
    job, ms, status, code, ok = json.loads(line.split(" ",1)[1])
    if not ok:
        raise SystemExit(f"판정 불일치 {env} {name} {status} {code} job_id={job} · 비교 중지")
    print(f"{env:7} {name} {status} {code} {ms:.1f} ms · job_id={job}", flush=True)
    return env, name, job, ms


def report(rows, logs):
    samples = {}
    for env, name, job, ms in rows:
        values = re.findall(r"predict_done job_id="+re.escape(job)+r" inference_ms=([0-9.]+)",logs)
        warm = f"predict_start job_id={job} reused=True" in logs
        if len(values)!=1 or not warm:
            raise SystemExit(f"추론 로그 또는 모델 재사용 확인 필요 · {job} · 요약 보류")
        infer = float(values[0])
        samples.setdefault((env,name),[]).append((ms,infer,ms-infer))
    print("문서별 중앙값(ms) · 비교 함수 전체 / Qwen / 나머지 추정")
    for name in "AB":
        totals = []
        for env in COMMANDS:
            values = samples[env,name]
            numbers = [median(col) for col in zip(*values)]
            totals.append(numbers[0])
            print(env,name,len(values),"건", " / ".join(f"{x:.1f}" for x in numbers))
        print(f"{name} 전체 중앙값 차이(K8s - Compose) {totals[1]-totals[0]:+.1f} ms")
    print(f"판정 {len(rows)}/{len(rows)} 일치 · 예열 제외")


def main():
    docs = {}
    for name, digest in DIGESTS.items():
        data=(Path(__file__).resolve().parents[1]/"document"/(name+".pdf")).read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise SystemExit("STEP 36-6-3 수정 PDF 확인 필요")
        docs[name]=data
    print("예열 2건 · 집계 제외",flush=True)
    for env in COMMANDS:
        measure(env,"A",docs["A"])
    rows=[]
    for i,order in enumerate(["AB","BA","BA","AB"]):
        print(f"본 측정 {i+1}/4",flush=True)
        for name in order:
            for env in (list(COMMANDS) if (i%2==0)==(name=="A") else list(COMMANDS)[::-1]):
                rows.append(measure(env,name,docs[name]))
    logs=subprocess.check_output(["docker","logs","--tail","1500","bond_step29-ai-1"],
                                 text=True,stderr=subprocess.STDOUT,timeout=20)
    report(rows,logs)


if __name__=="__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        print((e.stderr or "컨테이너 명령 실패")[-700:],file=sys.stderr)
        raise SystemExit(1)
    except subprocess.TimeoutExpired:
        raise SystemExit("시간 초과 · 워커와 AI 상태 확인")
