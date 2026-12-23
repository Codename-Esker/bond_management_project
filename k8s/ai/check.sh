#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
k() { kubectl --context kind-bond-dev -n bond "$@"; }
k get nodes -o 'custom-columns=NODE:.metadata.name,GPU:.status.allocatable.nvidia\.com/gpu'
docker inspect -f 'Compose AI · {{.State.Status}}' bond_step29-ai-1
python3 probe.py 127.0.0.1 health
failed=0
for pod in bond-pg-web bond-worker; do
  echo "=== $pod ==="
  k exec -i "deployment/$pod" -- python - host.docker.internal health < probe.py || failed=1
done
if [[ $failed != 0 ]]; then
  echo "Pod 연결 미확인 · 포트 설정을 유지하고 출력 결과를 확인하세요."
  exit 1
fi
case ${1:-health} in
  health) echo '두 Pod에서 FastAPI 응답 확인' ;;
  qwen)
    echo "=== bond-worker에서 가상 질문 1건 ==="
    k exec -i deployment/bond-worker -- python - host.docker.internal qwen < probe.py
    ;;
  *) echo 'bash k8s/ai/check.sh health 또는 qwen'; exit 2 ;;
esac
