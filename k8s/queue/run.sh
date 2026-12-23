#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
export KIND_EXPERIMENTAL_PROVIDER=docker
k() { kubectl --context kind-bond-dev -n bond "$@"; }
check_queue() {
  k exec -i deployment/bond-web -- env BOND_REDIS=redis://bond-redis:6379/0 python - < queue_probe.py
}
case ${1:-} in
  deploy)
    k rollout status deployment/bond-web --timeout=60s
    k get secret bond-web-dev-key -o name
    k apply -f redis.yaml
    k rollout status deployment/bond-redis --timeout=120s
    k create configmap bond-queue-probe --from-file=queue_probe.py --dry-run=client -o yaml | k apply -f -
    k apply -f worker.yaml
    k rollout status deployment/bond-worker --timeout=180s
    check_queue
    k get pods,svc
    ;;
  check) check_queue ;;
  logs) k logs deployment/bond-worker --tail=40 ;;
  *) echo 'bash k8s/queue/run.sh deploy|check|logs'; exit 2 ;;
esac
