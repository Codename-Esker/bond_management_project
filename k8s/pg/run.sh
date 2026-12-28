#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source ../common.sh
db_ready() { k rollout status deployment/bond-pg36 --timeout=240s; }
probe() { k exec -i deployment/bond-pg-web -- env PROBE_WRITE="$1" python - < verify.py; }
uid() { k get pod -l app=bond-pg36 -o jsonpath='{.items[0].metadata.uid}'; }
volume() { k get pvc bond-pg36-data -o jsonpath='{.spec.volumeName}'; }
case ${1:-} in
  update) bash ../release.sh pg ;;
  deploy)
    require_committed_release
    existing=$(k get deployment bond-pg-web --ignore-not-found -o name)
    if [[ -n "$existing" ]]; then
      exec bash ../release.sh pg
    fi
    pvc=$(k get pvc bond-pg36-data --ignore-not-found -o name)
    k get secret bond-web-dev-key -o name
    k get storageclass
    secret=$(k get secret bond-pg36-auth --ignore-not-found -o name)
    if [[ -z "$secret" ]]; then
      [[ -z "$pvc" ]] || { echo "기존 PVC의 인증 정보 복구 필요"; exit 1; }
      tmp=$(mktemp -d)
      trap 'rm -rf "$tmp"' EXIT
      python3 -c 'import secrets; print("admin="+secrets.token_hex(32)); print("app="+secrets.token_hex(32))' > "$tmp/auth"
      k create secret generic bond-pg36-auth --from-env-file="$tmp/auth"
    fi
    k apply -f db.yaml
    db_ready
    bash ../release.sh pg
    if [[ -z "$pvc" ]]; then
      k exec deployment/bond-pg-web -- python manage.py seed_demo
      probe yes
    else
      echo "기존 PVC 유지 · 데모 데이터와 검증 표식을 변경하지 않았습니다."
    fi
    k get pvc,pods
    ;;
  diagnose)
    k get pod -l app=bond-pg36 -o wide
    k get pvc bond-pg36-data
    k get svc bond-pg36
    k get endpointslice -l kubernetes.io/service-name=bond-pg36 -o wide
    k exec deployment/bond-pg36 -- pg_isready -h 127.0.0.1 -U bond_app -d bond_lab
    ;;
  read) probe no ;;
  resume)
    [[ $# == 6 ]] || { echo "resume OLD_UID PV MARKER CUSTOMERS LOANS"; exit 2; }
    old=$2
    pv=$3
    before="PostgreSQL bond_lab $4 Customer $5 Loan $6"
    db_ready
    ;;
  verify)
    db_ready
    old=$(uid)
    pv=$(volume)
    before=$(probe yes)
    [[ -n "$old" && -n "$pv" && "$before" == "PostgreSQL bond_lab "* ]] || exit 1
    echo "교체 전 $old · $before"
    k rollout restart deployment/bond-pg36
    db_ready
    ;;
  open) k port-forward --address 127.0.0.1 service/bond-pg-web 8050:80 ;;
  account) k exec -it deployment/bond-pg-web -- python manage.py createsuperuser --username demo36pg --email demo36pg@example.invalid ;;
  status) k get pods,pvc,svc ;;
  *) echo "bash k8s/pg/run.sh deploy|update|verify|resume|read|diagnose|status|account|open"; exit 2 ;;
esac

if [[ "$1" == verify || "$1" == resume ]]; then
    new=$(uid)
    echo "현재 볼륨 $(volume)"
    after=$(probe no)
    echo "교체 후 $new · $after"
    [[ -n "$new" && "$old" != "$new" && "$pv" == "$(volume)" && "$before" == "$after" ]] || { echo "검증 실패"; exit 1; }
    echo "PASS · DB Pod 교체 후 동일 볼륨, 표식, 고객 및 채권 건수 확인"
fi
