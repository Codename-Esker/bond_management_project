#!/usr/bin/env bash
# STEP 36-3 로컬 kind 실습 전용
set -euo pipefail
cd "$(dirname "$0")"
source k8s/common.sh
export KIND_EXPERIMENTAL_PROVIDER=docker
docker info >/dev/null 2>&1 || { echo "Docker Desktop 실행 후 WSL 연동을 확인하세요."; exit 1; }
test -s "$KUBECONFIG" || { echo "bond-dev.yaml 설정 파일이 없습니다."; exit 1; }
if [[ ${1:-} == start ]]; then
  bash bond-docker.sh start
  if [[ $(docker inspect -f '{{.State.Status}}' bond-dev-control-plane) == exited ]]; then
    docker start bond-dev-control-plane
  fi
  for i in {1..30}; do
    k --request-timeout=3s get nodes >/dev/null 2>&1 && break
    sleep 2
  done
fi
k wait --for=condition=Ready node/bond-dev-control-plane --timeout=90s
case ${1:-} in
  deploy)
    require_committed_release
    k get namespace bond
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    secret=$(k get secret bond-web-dev-key --ignore-not-found -o name)
    if [[ -z "$secret" ]]; then
      python3 -c "import secrets; print('key=' + secrets.token_urlsafe(64))" > "$tmp/secret.env"
      k create secret generic bond-web-dev-key --from-env-file="$tmp/secret.env"
    fi
    bash k8s/release.sh web
    k exec deployment/bond-web -- python -c 'import urllib.request as u; print("로그인 화면 HTTP",u.urlopen("http://127.0.0.1:8010/",timeout=5).status)'
    k get pods,svc
    ;;
  release|history|rollback) bash k8s/release.sh "$@" ;;
  account)
    k exec -it deployment/bond-web -- python manage.py createsuperuser --username demo36 --email demo36@example.invalid
    ;;
  open) k port-forward --address 127.0.0.1 service/bond-web 8040:80 ;;
  start|status) k get deployment,pods,svc ;;
  logs) k logs deployment/bond-web --tail=60 ;;
  *) echo "사용법: bash bond-k8s.sh start|deploy|release|history|rollback|account|open|status|logs"; exit 2 ;;
esac
