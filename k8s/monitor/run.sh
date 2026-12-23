#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
k() { kubectl --context kind-bond-dev -n bond "$@"; }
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
python3 k8s/monitor/check.py
k exec deployment/bond-pg-worker -- python -c '
from config.celery import app
from socket import gethostname
name="bond@"+gethostname()
reply=app.control.inspect(destination=[name],timeout=5).ping() or {}
if reply.get(name,{}).get("ok")!="pong":
    raise SystemExit("업무 워커 응답 미확인")
print("업무 워커 개별 응답 확인",name)'
