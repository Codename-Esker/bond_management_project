"""Temporary WSL resource collector for the bond-dev lab."""
import fcntl
import base64
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode

from resources import NODE, get, usage

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "docker/grafana"))
from alerts import local_api

CONFIG = ROOT / "docker/prometheus.yml"
PROM = "bond_step29-prometheus-1"
JOB = """  # BEGIN bond-lab-resources
  - job_name: bond-lab-resources
    scrape_interval: 15s
    static_configs:
      - targets: ["127.0.0.1:9137"]
  # END bond-lab-resources
"""
UID = "bond-lab-resources"
SOURCE = "/api/datasources/proxy/uid/bond-prom/api/v1/query?"
DS = {"type": "prometheus", "uid": "bond-prom"}


def configure(enable):
    original = CONFIG.read_text()
    base = original.replace(JOB, "").replace(JOB.replace("127.0.0.1", "host.docker.internal"), "")
    if not base.endswith("\n") or UID in base or original.count(JOB) > 1 or "k8s-django" not in base:
        sys.exit("Prometheus 설정 충돌 · 수정하지 않았습니다.")
    new = base + JOB if enable else base
    if original == new and not enable:
        return
    validate = 'f=$(mktemp); trap \'rm -f "$f"\' EXIT; cat > "$f"; /bin/promtool check config "$f"'
    subprocess.run(["docker", "exec", "-i", PROM, "sh", "-ec", validate],
                   input=new, text=True, check=True)
    if CONFIG.read_text() != original:
        sys.exit("설정 변경 감지 · 중단")
    try:
        CONFIG.write_text(new)
        subprocess.run(["docker", "kill", "--signal=HUP", PROM], check=True)
    except BaseException:
        CONFIG.write_text(original)
        raise


def render(stats, pods):
    if stats["node"]["nodeName"] != NODE:
        raise ValueError("노드 확인 필요")
    lines = []
    def emit(scope, data, labels=""):
        cpu, mem = usage(data)
        for key, value in (("cpu_m", cpu), ("memory_mib", mem)):
            if value is not None:
                lines.append(f"bond_lab_{scope}_{key}{labels} {value}")
    emit("node", stats["node"])
    index = {p["podRef"]["uid"]: p for p in stats["pods"] if p["podRef"]["namespace"] == "bond"}
    for pod in pods["items"]:
        meta, state = pod["metadata"], pod["status"]
        if state["phase"] in ("Succeeded", "Failed"):
            continue
        label = '{pod="' + meta["name"] + '"}'
        emit("pod", index.get(meta["uid"], {}), label)
        ready = any(c["type"] == "Ready" and c["status"] == "True" for c in state.get("conditions", []))
        count = sum(c["restartCount"] for c in state.get("containerStatuses", []))
        lines.extend([f"bond_lab_ready{label} {int(ready)}", f"bond_lab_restarts{label} {count}"])
    return ("\n".join(lines) + "\n").encode()


# Prometheus와 네트워크만 공유합니다. stdin으로 가공된 지표만 전달합니다.
RELAY = """
import sys, time, base64
from threading import Thread
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class Handler(BaseHTTPRequestHandler):
    snapshot = (0, b"")

    def do_GET(self):
        if self.path != "/metrics":
            return self.send_error(404)
        stamp, data = self.snapshot
        if not data or time.monotonic() - stamp > 40:
            return self.send_error(503)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass

with ThreadingHTTPServer(("127.0.0.1", 9137), Handler) as server:
    Thread(target=server.serve_forever, daemon=True).start()
    for line in sys.stdin.buffer:
        Handler.snapshot = time.monotonic(), base64.b64decode(line, validate=False)
"""


def sample():
    pods = get("pods", "-n", "bond", "-o", "json")
    stats = get("--raw", f"/api/v1/nodes/{NODE}/proxy/stats/summary")
    return base64.b64encode(render(stats, pods)) + b"\n"


def send(process, data):
    if process.poll() is not None:
        sys.exit("임시 수집기 종료 · 위 Docker 메시지 확인")
    process.stdin.write(data)
    process.stdin.flush()


@contextmanager
def relay(first):
    image = subprocess.check_output(
        ["docker", "inspect", "--format={{.Image}}", "bond_step29-web-1"], text=True
    ).strip()
    cmd = ["docker", "run", "--rm", "-i", "--pull=never", "--read-only",
           "--cap-drop=ALL", "--user=65534:65534", "--security-opt=no-new-privileges",
           "--network=container:" + PROM, "--entrypoint=python", image, "-I", "-B", "-u", "-c", RELAY]
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        send(process, first)
        for _ in range(15):
            if process.poll() is not None:
                sys.exit("임시 수집기 시작 실패 · Docker 메시지 확인")
            result = subprocess.run(["docker", "exec", PROM, "wget", "-T", "3", "-qO-",
                                     "http://127.0.0.1:9137/metrics"], capture_output=True, timeout=8)
            if result.returncode == 0 and b"bond_lab_node_cpu_m " in result.stdout:
                print("PASS · Prometheus 내부 127.0.0.1:9137 수집 확인", flush=True)
                break
            time.sleep(1)
        else:
            sys.exit("내부 수집기 응답 또는 노드 CPU 값 미확인 · Prometheus 설정 변경 전 중단")
        yield process
    finally:
        try:
            process.stdin.close()
        except BrokenPipeError:
            pass
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=5)


def dashboard(api, create):
    up = api(SOURCE + urlencode({"query": 'up{job="bond-lab-resources"}'}))["data"]["result"]
    if len(up) != 1 or up[0]["value"][1] != "1":
        return False
    panels = []
    keys = ["node_cpu_m", "node_memory_mib", "pod_cpu_m", "pod_memory_mib", "ready", "restarts"]
    titles = ["노드 CPU (m)", "노드 메모리 (MiB)", "Pod CPU (m)", "Pod 메모리 (MiB)",
              "Pod 준비 상태 (1 정상)", "Pod별 재시작 누계"]
    groups = []
    for i, key in enumerate(keys):
        expr = 'bond_lab_' + key + '{job="bond-lab-resources"}'
        rows = api(SOURCE + urlencode({"query": expr}))["data"]["result"]
        if not rows:
            return False
        if i >= 2:
            groups.append({r["metric"]["pod"] for r in rows})
        target = dict(refId="A", expr=expr, legendFormat=NODE if i < 2 else "{{pod}}", datasource=DS)
        panels.append(dict(id=i+1, title=titles[i], type="timeseries", datasource=DS,
                           gridPos=dict(x=12*(i%2), y=9*(i//2), w=12, h=9), targets=[target],
                           fieldConfig={"defaults":{"min":0,"unit":"short"},"overrides":[]}))
    if not all(group == groups[0] for group in groups):
        return False
    board = dict(uid=UID, title="채권관리 · Kubernetes 자원 추이", schemaVersion=39,
                 timezone="Asia/Seoul", refresh="15s", time={"from":"now-15m","to":"now"}, panels=panels)
    route = "/api/dashboards/uid/" + UID
    try:
        saved = api(route)
    except HTTPError as exc:
        if not create or exc.code != 404:
            raise
        api("/api/dashboards/db", {"dashboard": board, "overwrite": False})
        saved = api(route)
    def expressions(b):
        return [t["expr"] for p in b["panels"] for t in p["targets"]]
    if expressions(saved["dashboard"]) != expressions(board) or len(saved["dashboard"]["panels"]) != 6:
        sys.exit("기존 대시보드 구성 확인 필요 · 덮어쓰지 않았습니다.")
    print("PASS · 자원 지표 6종 · Pod", len(groups[0]), "개 · Grafana 패널 6개")
    print("http://127.0.0.1:3000" + saved["meta"]["url"])
    return True


def main(mode):
    if mode == "check":
        if not dashboard(local_api(), False):
            sys.exit("측정 데이터 미확인 · run 실행 상태 확인")
        return
    if mode not in ("run", "restore"):
        sys.exit("python3 k8s/monitor/resource_graph.py run|check|restore")
    with (Path.home()/".bond-resource.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if mode == "restore":
            configure(False)
            return
        api = local_api()
        with relay(sample()) as process:
            configure(True)
            try:
                for _ in range(12):
                    time.sleep(5)
                    send(process, sample())
                    if dashboard(api, True):
                        break
                else:
                    sys.exit("60초 이상 수집 불완전 · 자원 설정 복원")
                print("15초 간격 측정 중 · 종료 Ctrl+C", flush=True)
                while True:
                    time.sleep(15)
                    send(process, sample())
            finally:
                configure(False)
                print("자원 수집 설정 제거 · 기존 구성 재로드 요청 완료")


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv)==2 else "")
    except KeyboardInterrupt:
        print("종료")
    except BlockingIOError:
        sys.exit("이미 실행 중입니다.")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        sys.exit(f"점검 필요 · {exc}")
