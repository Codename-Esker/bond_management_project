"""기존 파일의 바인드 마운트를 유지하고 추가한 두 작업만 관리합니다."""
from pathlib import Path
import subprocess
import sys

prom = "bond_step29-prometheus-1"
path = Path("docker/prometheus.yml")
block = Path("k8s/monitor/jobs.txt").read_text()
old = path.read_text()
base = old.replace(block, "")
if "bond36 metrics" in base or "k8s-django" in base or "k8s-pipeline" in base:
    raise SystemExit("기존 Kubernetes 설정 충돌 · 변경 중단")
if not base.startswith("global:") or base.count("scrape_configs:") != 1:
    raise SystemExit("Prometheus 기존 설정 확인 필요")
new = base if sys.argv[1]=="remove" else base.rstrip("\n")+"\n"+block
if old == new:
    print("이미 설정됨")
    sys.exit(0)
cmd = ["docker","exec","-i",prom,"sh","-ec",
       'f=$(mktemp); trap \'rm -f "$f"\' EXIT; cat > "$f"; /bin/promtool check config "$f"']
subprocess.run(cmd, input=new, text=True, check=True)
if path.read_text()!=old:
    raise SystemExit("작업 도중 설정 변경 감지")
try:
    path.write_text(new)
    subprocess.run(["docker","kill","--signal=HUP",prom],check=True)
except Exception:
    path.write_text(old)
    raise
