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
  k get pods -l "app=$app" -o json | python3 k8s/verify_image.py pods "$expected" "$container"
  if [[ $container == worker ]]; then
    local role=practice
    [[ $app != bond-pg-worker ]] || role=business
    k exec -i "deployment/$app" -- python - "$role" < k8s/monitor/worker.py
  fi
}

history() {
  k get rs -l "app=$1" -o 'custom-columns=REV:.metadata.annotations.deployment\.kubernetes\.io/revision,IMAGE:.spec.template.spec.containers[*].image,NAME:.metadata.name'
}

exec 8>"${XDG_RUNTIME_DIR:-$HOME}/.bond-release.lock"
flock -n 8 || { echo "다른 배포가 진행 중입니다."; exit 1; }

# 변경을 시도한 대상만 역순으로 안내합니다. DB와 볼륨은 자동 복원하지 않습니다.
declare -A previous=()
attempted=()
finished=()
tmp=$(mktemp -d)
report_exit() {
  local rc=$? target current old
  trap - EXIT
  rm -rf "$tmp"
  if (( rc && ${#attempted[@]} )); then
    echo "배포 중단 · 검증 완료: ${finished[*]:-없음} · DB 마이그레이션 여부를 먼저 확인하세요." >&2
    for target in "${attempted[@]}"; do
      old=${previous[$target]}
      current=$(revision_of "${apps[$target]}") || current=unknown
      echo "$target 적용 시도 · 이전 ${old:-없음} → 현재 ${current:-없음}" >&2
      if [[ $old =~ ^[1-9][0-9]*$ && $old != "$current" ]]; then
        echo "복원 후보: bash bond-k8s.sh rollback $target $old" >&2
      else
        echo "리비전 변경 미확인 · bash bond-k8s.sh history $target" >&2
      fi
    done
  fi
  exit "$rc"
}
revision_of() {
  k get deployment "$1" --ignore-not-found -o 'jsonpath={.metadata.annotations.deployment\.kubernetes\.io/revision}'
}
check_restore() {
  local app=$1 revision_number=$2 container=web uid config
  local -a refs
  [[ $app != *worker ]] || container=worker
  uid=$(k get deployment "$app" -o jsonpath='{.metadata.uid}')
  k get rs -l "app=$app" -o json | python3 k8s/revision.py "$uid" "$revision_number" "$container" > "$tmp/refs"
  mapfile -t refs < "$tmp/refs"
  expected=${refs[0]}
  for config in "${refs[@]:1}"; do k get configmap "$config" -o name; done
  python3 k8s/verify_image.py load "$expected"
  k get deployment "$app" -o json | python3 k8s/revision.py baseline > /dev/null
}
trap report_exit EXIT

case ${1:-} in
  history|rollback)
    case ${2:-} in web|pg|queue|bridge) app=${apps[$2]} ;; *) exit 2 ;; esac
    history "$app"
    [[ $1 == rollback ]] || exit 0
    [[ ${3:-} =~ ^[1-9][0-9]*$ ]] || { echo "복원할 리비전 번호가 필요합니다."; exit 2; }
    check_restore "$app" "$3"
    previous[$2]=$(revision_of "$app")
    k rollout undo "deployment/$app" --to-revision="$3" --dry-run=server
    attempted=("$2")
    k rollout undo "deployment/$app" --to-revision="$3"
    verify "$app" "$expected"
    k get deployment "$app" -o json | python3 k8s/revision.py baseline > "$tmp/baseline.json"
    k apply set-last-applied -f "$tmp/baseline.json" --create-annotation=false
    exit ;;
  web|pg|queue|bridge|release) ;;
  *) echo "web | pg | queue | bridge | release | history 대상 | rollback 대상 리비전"; exit 2 ;;
esac

require_committed_release
revision=$(git rev-parse HEAD)
base=$(docker image inspect --format '{{.Id}}' bond_step29-web:latest)
tag="${revision:0:12}-${base:7:12}"
image="bond-web:$tag"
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
fi

for target in "${targets[@]}"; do
  dir="$tmp/k8s/$target"
  printf '\nimages:\n  - name: bond-web\n    newTag: "%s"\n' "$tag" >> "$dir/kustomization.yaml"
  kubectl kustomize "$dir" > "$tmp/$target.yaml"
  grep -Fq "image: $image" "$tmp/$target.yaml"
  k apply --dry-run=server -f "$tmp/$target.yaml"
  history "${apps[$target]}"
  app=${apps[$target]}
  previous[$target]=$(revision_of "$app")
  if [[ -n ${previous[$target]} ]]; then
    k rollout status "deployment/$app" --timeout=15s
    check_restore "$app" "${previous[$target]}"
    echo "변경 전 상태 복원 명령 · bash bond-k8s.sh rollback $target ${previous[$target]}"
  fi
done
if ! docker image inspect "$image" >/dev/null 2>&1; then
  docker build -f "$tmp/k8s/web/Dockerfile" --label "org.opencontainers.image.revision=$revision" \
    --label "bond.base=$base" -t "$image" "$tmp"
fi
[[ $(docker image inspect --format '{{index .Config.Labels "org.opencontainers.image.revision"}} {{index .Config.Labels "bond.base"}}' "$image") == "$revision $base" ]]
python3 k8s/verify_image.py load "$image"
for target in "${targets[@]}"; do
  current=$(revision_of "${apps[$target]}")
  [[ $current == "${previous[$target]}" ]] || { echo "$target 배포 중 외부 변경 감지"; exit 1; }
  attempted=("$target" "${attempted[@]}")
  k apply -f "$tmp/$target.yaml"
  verify "${apps[$target]}" "$image"
  finished+=("$target")
done
