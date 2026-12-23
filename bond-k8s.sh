#!/usr/bin/env bash
# STEP 36-3 로컬 kind 실습 전용
set -euo pipefail
cd "$(dirname "$0")"
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
export KIND_EXPERIMENTAL_PROVIDER=docker
k() { kubectl --context kind-bond-dev -n bond "$@"; }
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
    k get namespace bond
    docker image inspect bond_step29-web:latest >/dev/null
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    # 커밋된 코드만 포함합니다. DB, 업로드, 환경 파일은 제외합니다.
    git archive HEAD backend/manage.py 'backend/config/*.py' 'backend/customers/*.py' \
      'backend/templates/*.html' 'backend/static/*.css' 'backend/static/*.js' \
      ai_service/app/manual/guides.json | tar -x -C "$tmp"
    test -f "$tmp/backend/customers/migrations/0015_scanjob.py"
    test -f "$tmp/backend/templates/registration/login.html"
    docker build -f k8s/web/Dockerfile -t bond-web:step36-3 "$tmp"
    kind load docker-image bond-web:step36-3 --name bond-dev
    secret=$(k get secret bond-web-dev-key --ignore-not-found -o name)
    if [[ -z "$secret" ]]; then
      python3 -c "import secrets; print('key=' + secrets.token_urlsafe(64))" > "$tmp/secret.env"
      k create secret generic bond-web-dev-key --from-env-file="$tmp/secret.env"
    fi
    k apply -f k8s/web/web.yaml
    k rollout status deployment/bond-web --timeout=180s
    k exec deployment/bond-web -- python -c 'import urllib.request as u; print("로그인 화면 HTTP",u.urlopen("http://127.0.0.1:8010/",timeout=5).status)'
    k get pods,svc
    ;;
  account)
    k exec -it deployment/bond-web -- python manage.py createsuperuser --username demo36 --email demo36@example.invalid
    ;;
  open) k port-forward --address 127.0.0.1 service/bond-web 8040:80 ;;
  start|status) k get deployment,pods,svc ;;
  logs) k logs deployment/bond-web --tail=60 ;;
  *) echo "사용법: bash bond-k8s.sh start|deploy|account|open|status|logs"; exit 2 ;;
esac
