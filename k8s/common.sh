# bond-dev 실습 클러스터 전용. 호출한 스크립트의 작업 폴더는 유지합니다.
export KUBECONFIG="$HOME/.kube/bond-dev.yaml"
k() { kubectl --context kind-bond-dev -n bond "$@"; }
