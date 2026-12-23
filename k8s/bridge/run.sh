#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
k() { kubectl --context kind-bond-dev -n bond "$@"; }
ready() { k rollout status "deployment/$1" --timeout=180s; }
health() { k exec -i "deployment/$1" -- python - ai health < ../ai/probe.py; }
check() {
  health bond-pg-web
  health bond-pg-worker
  k exec -i deployment/bond-pg-web -- python - < bridge36.py
}
case ${1:-} in
  deploy)
    ready bond-pg-web
    ready bond-redis
    bash ../pg/run.sh read
    service=$(k get svc ai --ignore-not-found -o name)
    if [[ -n "$service" && $(k get svc ai -o jsonpath='{.metadata.labels.bond-step}') != bridge36 ]]; then
      echo "기존 ai 서비스 발견 · 변경 중지"; exit 1
    fi
    k apply -f ai.yaml
    for i in {1..12}; do
      if health bond-pg-web; then break; fi
      if [[ $i == 12 ]]; then echo "ai 주소 확인 실패 · 웹 변경 중지"; exit 1; fi
      sleep 3
    done
    k create configmap bond-bridge36 --from-file=bridge36.py --dry-run=client -o yaml | k apply -f -
    k apply -f worker.yaml
    ready bond-pg-worker
    health bond-pg-worker
    k set env deployment/bond-pg-web BOND_IN_COMPOSE=1 BOND_REDIS=redis://bond-redis:6379/0
    ready bond-pg-web
    check
    ;;
  check) check ;;
  logs) k logs deployment/bond-pg-worker --tail=45 ;;
  web-reset)
    k set env deployment/bond-pg-web BOND_IN_COMPOSE- BOND_REDIS-
    ready bond-pg-web ;;
  *) echo 'bash k8s/bridge/run.sh deploy|check|logs|web-reset'; exit 2 ;;
esac
