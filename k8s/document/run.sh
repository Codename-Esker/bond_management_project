#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
k() { kubectl --context kind-bond-dev -n bond "$@"; }
case ${1:-} in
  inspect|test)
    k rollout status deployment/bond-pg-worker --timeout=90s
    k rollout status deployment/bond-pg-web --timeout=90s
    k exec -i deployment/bond-pg-worker -- python - ai health < ../ai/probe.py
    python3 - "$1" <<'PY' | k exec -i deployment/bond-pg-web -- python -u -
import sys
from pathlib import Path
print("ACTION =", repr(sys.argv[1]))
print("ORIGINAL =", repr({n: Path("original", n+".pdf").read_bytes() for n in "AB"}))
print("PDF =", repr({n: Path(n+".pdf").read_bytes() for n in "AB"}))
print(Path("check.py").read_text(encoding="utf-8"))
PY
    ;;
  history) k exec deployment/bond-pg-web -- python manage.py scan_history ;;
  logs) k logs deployment/bond-pg-worker --tail=80 ;;
  *) echo "bash k8s/document/run.sh inspect|test|history|logs"; exit 2 ;;
esac
