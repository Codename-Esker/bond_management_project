# bond-dev 실습 클러스터 전용. 호출한 스크립트의 작업 폴더는 유지합니다.
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
k() { kubectl --context kind-bond-dev -n bond "$@"; }

# 빌드 대상과 배포 스크립트가 같은 커밋인지 서비스 변경 전에 확인합니다.
require_committed_release() {
  local root changes
  root=$(git rev-parse --show-toplevel)
  changes=$(git -C "$root" status --porcelain -- backend ai_service/app/manual/guides.json k8s bond-k8s.sh)
  if [[ -n "$changes" ]]; then
    echo "배포 대상에 미커밋 변경이 있습니다. 커밋 후 다시 실행하세요." >&2
    return 1
  fi
}
