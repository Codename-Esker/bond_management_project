#!/usr/bin/env bash
# 커밋된 버전만 빌드합니다. DB 초기화, 이미지 삭제, ConfigMap 정리는 하지 않습니다.
set -euo pipefail
cd "$(dirname "$0")/.."
source k8s/common.sh
export KIND_EXPERIMENTAL_PROVIDER=docker
declare -A apps=([web]=bond-web [queue]=bond-worker [pg]=bond-pg-web [bridge]=bond-pg-worker)

verify() {
  local app=$1 expected=$2 container=web
  [[ $app != *worker ]] || container=worker
  k rollout status "deployment/$app" --timeout=480s
  k get pods -l "app=$app" -o json | python3 k8s/verify_image.py "$container" "$expected"
}

history() {
  k get rs -l "app=$1" -o 'custom-columns=REV:.metadata.annotations.deployment\.kubernetes\.io/revision,IMAGE:.spec.template.spec.containers[*].image,NAME:.metadata.name'
}

exec 8>"${XDG_RUNTIME_DIR:-$HOME}/.bond-release.lock"
flock -n 8 || { echo "다른 배포가 진행 중입니다."; exit 1; }

case ${1:-} in
  history|rollback)
    case ${2:-} in web|pg|queue|bridge) app=${apps[$2]} ;; *) exit 2 ;; esac
    history "$app"
    [[ $1 == rollback ]] || exit 0
    [[ ${3:-} =~ ^[1-9][0-9]*$ ]] || { echo "복원할 리비전 번호가 필요합니다."; exit 2; }
    expected=$(k get rs -l "app=$app" -o json | python3 -c '
import json,sys
app,rev=sys.argv[1:]
matches=[r for r in json.load(sys.stdin)["items"]
         if r["metadata"]["annotations"].get("deployment.kubernetes.io/revision")==rev
         and any(o["kind"]=="Deployment" and o["name"]==app for o in r["metadata"]["ownerReferences"])]
if len(matches)!=1:
    sys.exit("복원할 리비전을 확인하세요.")
spec=matches[0]["spec"]["template"]["spec"]
print(next(c["image"] for c in spec["containers"] if c["name"] in ("web","worker")))' "$app" "$3")
    k rollout undo "deployment/$app" --to-revision="$3" --dry-run=server
    k rollout undo "deployment/$app" --to-revision="$3"
    verify "$app" "$expected"
    exit ;;
  web|pg|queue|bridge|release) ;;
  *) echo "web | pg | queue | bridge | release | history 대상 | rollback 대상 리비전"; exit 2 ;;
esac

require_committed_release
revision=$(git rev-parse HEAD)
base=$(docker image inspect --format '{{.Id}}' bond_step29-web:latest)
tag="${revision:0:12}-${base:7:12}"
image="bond-web:$tag"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git archive "$revision" backend/manage.py 'backend/config/*.py' 'backend/customers/*.py' \
  'backend/templates/*.html' 'backend/static/*.css' 'backend/static/*.js' \
  ai_service/app/manual/guides.json k8s | tar -x -C "$tmp"
test -f "$tmp/backend/customers/migrations/0015_scanjob.py"
test -f "$tmp/backend/templates/registration/login.html"

# 통합 갱신은 이미 연동된 업무 환경만 대상으로 하며, 실습 DB를 다시 만들지 않습니다.
targets=("$1")
if [[ $1 == release ]]; then
  targets=(bridge pg)
  k get deployment bond-pg-web bond-pg-worker
  practice=$(k get deployment bond-worker --ignore-not-found -o name)
  if [[ -n "$practice" ]]; then targets+=(queue); fi
  cat >> "$tmp/k8s/pg/kustomization.yaml" <<'PATCH'
  - target: {kind: Deployment}
    patch: |-
      apiVersion: apps/v1
      kind: Deployment
      metadata: {name: bond-pg-web}
      spec:
        template:
          spec:
            containers:
              - name: web
                env:
                  - {name: BOND_IN_COMPOSE, value: "1"}
                  - {name: BOND_REDIS, value: "redis://bond-redis:6379/0"}
PATCH
fi

for target in "${targets[@]}"; do
  dir="$tmp/k8s/$target"
  printf '\nimages:\n  - name: bond-web\n    newTag: "%s"\n' "$tag" >> "$dir/kustomization.yaml"
  kubectl kustomize "$dir" > "$tmp/$target.yaml"
  grep -Fq "image: $image" "$tmp/$target.yaml"
  k apply --dry-run=server -f "$tmp/$target.yaml"
  history "${apps[$target]}"
  previous=$(k get deployment "${apps[$target]}" --ignore-not-found -o 'jsonpath={.metadata.annotations.deployment\.kubernetes\.io/revision}')
  if [[ $previous =~ ^[1-9][0-9]*$ ]]; then
    echo "변경 전 상태 복원 명령 · bash bond-k8s.sh rollback $target $previous"
  fi
done
if ! docker image inspect "$image" >/dev/null 2>&1; then
  docker build -f "$tmp/k8s/web/Dockerfile" --label "org.opencontainers.image.revision=$revision" \
    --label "bond.base=$base" -t "$image" "$tmp"
fi
[[ $(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}} {{index .Config.Labels "bond.base"}}' "$image") == "$revision $base" ]]
kind load docker-image "$image" --name bond-dev
for target in "${targets[@]}"; do
  k apply -f "$tmp/$target.yaml"
  verify "${apps[$target]}" "$image"
done
