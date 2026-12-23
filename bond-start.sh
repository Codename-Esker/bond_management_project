#!/usr/bin/env bash
# WSL 실습용 · 기존 클러스터만 사용합니다.
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
mode=${1:-start}
case "$mode" in
  start|check) ;;
  *) echo "사용법: bash bond-start.sh [start|check]"; exit 2 ;;
esac
stop_with_message() { echo "$1" >&2; exit 1; }
for f in bond-k8s.sh bond-docker.sh docker/prometheus.yml k8s/monitor/{run.sh,config.py,check.py,jobs.txt,proxy.yaml,dashboard.py,dashboard.json} "$KUBECONFIG"; do
  [[ -s "$f" ]] || stop_with_message "파일 확인 필요 · $f"
done
exec 9>"${XDG_RUNTIME_DIR:-$HOME}/.bond-dev-start.lock"
flock -n 9 || stop_with_message "다른 통합 점검이 진행 중입니다."
k() { kubectl --context kind-bond-dev -n bond "$@"; }
echo "[1/4] Docker Desktop과 WSL 연결 확인"
for i in {1..30}; do
  if command -v kubectl >/dev/null && timeout 4 docker info >/dev/null 2>&1; then break; fi
  if [[ $mode == check || $i == 30 ]]; then
    stop_with_message "Docker Desktop을 실행하고 WSL Integration과 kubectl을 확인하세요."
  fi
  sleep 2
done
docker inspect bond-dev-control-plane >/dev/null 2>&1 || stop_with_message "기존 kind 노드를 찾지 못했습니다. 자동 생성하지 않습니다."
echo "[2/4] Compose 및 Kubernetes 상태"
if [[ $mode == start ]]; then
  bash bond-k8s.sh start
else
  bash bond-docker.sh monitor-check
  bash bond-k8s.sh status
fi
for app in bond-pg36 bond-redis bond-pg-web bond-pg-worker; do
  k rollout status "deployment/$app" --timeout=150s
  [[ $(k get deployment "$app" -o jsonpath='{.status.readyReplicas}') =~ ^[1-9][0-9]*$ ]] || stop_with_message "$app 준비된 Pod 확인 필요"
done
echo "[3/4] Prometheus 수집 및 업무용 워커 점검"
if [[ $mode == start ]]; then
  # 설정 파일에는 있으나 실행 중인 수집 목록에만 누락된 경우 다시 읽습니다.
  if grep -q 'BEGIN bond36 metrics' docker/prometheus.yml; then
    active=$(python3 - <<'PY'
import json
from urllib.request import urlopen
with urlopen("http://127.0.0.1:9090/api/v1/targets?state=active",timeout=5) as r:
    jobs={t["labels"].get("job") for t in json.load(r)["data"]["activeTargets"]}
print("yes" if {"k8s-pipeline","k8s-django"} <= jobs else "no")
PY
)
    if [[ $active == no ]]; then
      docker exec bond_step29-prometheus-1 /bin/promtool check config /etc/prometheus/prometheus.yml
      docker kill --signal=HUP bond_step29-prometheus-1 >/dev/null
    fi
  fi
  bash k8s/monitor/run.sh deploy
else
  bash k8s/monitor/run.sh check
fi
echo "[4/4] Grafana Kubernetes 대시보드"
if [[ $mode == start ]]; then
  python3 k8s/monitor/dashboard.py deploy
else
  python3 k8s/monitor/dashboard.py check
fi
echo "PASS · 수집 대상 6개, 업무 워커, Grafana 패널 18개 확인"
