"""STEP 36-7-7 · Single GPU WSL lab. Reuse the STEP 36-7-5 relay."""
import base64
import fcntl
import math
import subprocess
import sys
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from statistics import mean
from urllib.error import HTTPError
from urllib.parse import urlencode

from resource_graph import DS, NODE, SOURCE, configure, local_api, relay, sample, send

UID = "bond-lab-gpu36"
GPU = ["gpu_avg", "gpu_peak", "vram_peak_mib", "vram_percent", "temp_peak", "power_peak"]
CMD = ["nvidia-smi", "-i", "0", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
       "--format=csv,noheader,nounits", "-lms", "500"]


@contextmanager
def gpu_stream():
    samples = deque(maxlen=100)
    proc = subprocess.Popen(CMD, stdout=subprocess.PIPE, text=True, start_new_session=True)

    def read():
        for line in proc.stdout:
            try:
                values = tuple(map(float, line.split(",")))
            except ValueError:
                continue
            if len(values) == 5 and all(map(math.isfinite, values)) and values[2] > 0:
                samples.append((time.monotonic(), values))

    thread = Thread(target=read, daemon=True)
    thread.start()
    try:
        for _ in range(50):
            if samples:
                break
            if proc.poll() is not None:
                break
            time.sleep(.2)
        if not samples:
            sys.exit("GPU 0 수치 5종 미수신 · nvidia-smi 출력 확인")
        yield samples
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        thread.join(2)
        proc.stdout.close()


def metrics(samples):
    now = time.monotonic()
    recent = [(t, v) for t, v in samples.copy() if now-t <= 30]
    if not recent or now-recent[-1][0] > 5:
        sys.exit("GPU 표본이 5초 이상 갱신되지 않았습니다.")
    util, used, total, temp, power = zip(*(v for _, v in recent))
    values = [mean(util), max(util), max(used), max(100*u/t for u,t in zip(used,total)),
              max(temp), max(power)]
    return "".join(f"bond_lab_{key} {value:.4f}\n" for key,value in zip(GPU, values)).encode()


def snapshot(samples):
    data = base64.b64decode(sample()) + metrics(samples)
    return base64.b64encode(data) + b"\n"


def dashboard(api, create):
    def query(expr):
        return api(SOURCE + urlencode({"query":expr}))["data"]["result"]
    up = query('up{job="bond-lab-resources"}')
    if len(up) != 1 or up[0]["value"][1] != "1":
        return False
    raw = query('{job="bond-lab-resources",__name__=~"bond_lab_.+"}')
    keys = GPU + ["node_cpu_m","node_memory_mib","pod_cpu_m","pod_memory_mib","ready","restarts"]
    titles = ["GPU 평균 사용률 (%)","GPU 최대 사용률 (%)","최대 VRAM (MiB)","최대 VRAM 점유율 (%)",
              "GPU 최고 온도 (°C)","GPU 최대 전력 (W)","노드 CPU (m)","노드 메모리 (MiB)",
              "Pod CPU (m)","Pod 메모리 (MiB)","Pod 준비 상태 (1 정상)","Pod별 재시작 누계"]
    panels, groups = [], []
    for i, key in enumerate(keys):
        name = "bond_lab_" + key
        rows = [r for r in raw if r["metric"]["__name__"] == name]
        if not rows:
            return False
        if i >= 8:
            groups.append({r["metric"]["pod"] for r in rows})
        expr = name + '{job="bond-lab-resources"}'
        legend = "GPU 0 · 최근 30초" if i < 6 else NODE if i < 8 else "{{pod}}"
        target = dict(refId="A",expr=expr,legendFormat=legend,datasource=DS)
        panels.append(dict(id=i+1,type="timeseries",title=titles[i],datasource=DS,targets=[target],
                           gridPos=dict(x=12*(i%2),y=8*(i//2),w=12,h=8),
                           fieldConfig={"defaults":{"min":0,"unit":"none"},"overrides":[]}))
    if any(g != groups[0] for g in groups):
        return False
    board = dict(uid=UID,title="채권관리 · Kubernetes와 GPU 통합 측정",schemaVersion=39,
                 timezone="Asia/Seoul",refresh="15s",time={"from":"now-15m","to":"now"},panels=panels)
    route = "/api/dashboards/uid/" + UID
    try:
        saved = api(route)
    except HTTPError as e:
        if not create or e.code != 404:
            raise
        api("/api/dashboards/db", {"dashboard":board,"overwrite":False})
        saved = api(route)
    def expressions(items):
        return [p["targets"][0]["expr"] for p in items]
    if expressions(saved["dashboard"]["panels"]) != expressions(panels):
        sys.exit("기존 화면과 구성이 달라 중단했습니다.")
    print(f"PASS · GPU 6종 · Kubernetes 6종 · Pod {len(groups[0])}개 · 패널 12개")
    print("http://127.0.0.1:3000" + saved["meta"]["url"], flush=True)
    return True


def main(mode):
    if mode == "check":
        if not dashboard(local_api(), False):
            sys.exit("데이터 미확인 · 수집기와 Prometheus 상태 확인")
        return
    if mode not in ("run","restore"):
        sys.exit("python3 k8s/monitor/integrated.py run|check|restore")
    with (Path.home()/".bond-resource.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if mode == "restore":
            configure(False)
            return
        api = local_api()
        with gpu_stream() as samples, relay(snapshot(samples)) as process:
            configure(True)
            try:
                for _ in range(12):
                    time.sleep(5)
                    send(process,snapshot(samples))
                    if dashboard(api,True):
                        break
                else:
                    sys.exit("수집 확인 시간 초과")
                print("통합 측정 중 · 종료 Ctrl+C",flush=True)
                while True:
                    time.sleep(10)
                    send(process,snapshot(samples))
            finally:
                configure(False)
                print("임시 수집 설정 제거 · 재로드 요청 완료")


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv)==2 else "")
    except KeyboardInterrupt:
        print("종료")
    except BlockingIOError:
        sys.exit("기존 자원 수집기를 먼저 Ctrl+C로 종료하세요.")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as e:
        sys.exit(f"점검 필요 · {e}")
