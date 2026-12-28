#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
source k8s/common.sh
prom=bond_step29-prometheus-1
case ${1:-} in
  deploy)
    k rollout status deployment/bond-pg-web --timeout=90s
    docker exec "$prom" /bin/promtool check ready --url=http://127.0.0.1:9090
    k apply -f k8s/monitor/proxy.yaml
    k rollout status deployment/bond-metrics-only --timeout=150s
    if ! docker inspect -f '{{range $key, $v := .NetworkSettings.Networks}}{{println $key}}{{end}}' "$prom" | grep -qx kind; then
      docker network connect kind "$prom"
    fi
    for path in metrics pipeline-metrics; do
      docker exec "$prom" sh -ec 'wget -T 5 -qO- "http://bond-dev-control-plane:31037/$1" | grep -q "^bond_"' sh "$path"
    done
    python3 k8s/monitor/config.py add
    ;;
  check) ;;
  remove)
    python3 k8s/monitor/config.py remove
    k delete -f k8s/monitor/proxy.yaml --ignore-not-found
    echo "Docker 네트워크 연결은 유지합니다."
    exit 0 ;;
  *) echo "bash k8s/monitor/run.sh deploy|check|remove"; exit 2 ;;
esac
# 지표 조회에 실패하더라도 개별 응답과 실제 버전을 먼저 확인합니다.
status=0
k exec -i deployment/bond-pg-worker -- python - business < k8s/monitor/worker.py || status=1
if [[ -n $(k get deployment bond-worker --ignore-not-found -o name) ]]; then
  k exec -i deployment/bond-worker -- python - practice < k8s/monitor/worker.py || echo "실습 워커 미응답"
fi
python3 k8s/monitor/check.py || status=1
exit "$status"
