#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")"
docker compose version
if [[ ! -f .env.local ]]; then echo '.env.local 파일을 확인하세요.'; exit 1; fi
set -a
source ./.env.local
set +a
set -u
export BOND_UID="$(id -u)" BOND_GID="$(id -g)"
base=(docker compose -p bond_step29 -f compose.bond.yaml)
source docker/bond/postgres.sh
if [[ -f "$pg_file" ]]; then use_postgres; fi
case "${1:-}" in
  pg-init) init_postgres ;;
  queue-check)
    "${base[@]}" exec -T redis redis-cli ping
    "${base[@]}" exec -T worker python -m celery -A config.celery:app inspect ping -t 5
    ;;
  db-info)
    "${base[@]}" exec -T web python manage.py shell -c '
from django.db import connection
from customers.models import Customer, Loan, CollectionEntry, CaseScan
print("DB", connection.vendor)
for table in (Customer, Loan, CollectionEntry, CaseScan):
    print(table.__name__, table.objects.count())'
    ;;
  gpu|cpu)
    stack=("${base[@]}")
    for file in backend/manage.py ai_service/app/manual/guides.json; do
      [[ -s "$file" ]] || { echo "파일 확인 필요 $file"; exit 1; }
    done
    [[ -f "$pg_file" || ( -w backend && -s backend/db.sqlite3 && -w backend/db.sqlite3 ) ]] || { echo 'DB 쓰기 권한을 확인하세요.'; exit 1; }
    if [[ "$1" == gpu ]]; then
      [[ -d ai_service/models/models--Qwen--Qwen3-4B-Instruct-2507/snapshots ]] || {
        echo 'ai_service/models에서 Qwen 캐시를 찾지 못했습니다. 기본 기능은 bash bond-docker.sh cpu 로 실행하세요.'
        exit 1
      }
      stack+=(-f compose.bond.gpu.yaml)
    fi
    "${stack[@]}" config --quiet
    if [[ ! -f "$pg_file" && ! -f "$HOME/bond_backups/.step29-ready" ]]; then
      sqlite_backup
      touch "$HOME/bond_backups/.step29-ready"
    fi
    "${stack[@]}" up --build -d --wait
    "${stack[@]}" ps
    if ! "${stack[@]}" exec -T web python manage.py migrate --check; then
      echo "DB 점검 실패 · 아래 적용 예정 목록과 STEP29.md를 확인하세요."
      "${stack[@]}" exec -T web python manage.py migrate --plan
      exit 1
    fi
    "${stack[@]}" exec -T web python manage.py shell -c '
from customers.ai_client import call_ai
result = call_ai("/manual/search", {"question":"약속금액 중 일부만 입금되면 어떻게 표시되나요?"})
assert result["results"][0]["id"] == "M03", "매뉴얼 응답 확인 필요"
print("Django → FastAPI 연결 성공 · M03")'
    if [[ "$1" == gpu ]]; then
      "${stack[@]}" exec -T ai python -c '
import torch
if not torch.cuda.is_available():
    raise SystemExit("컨테이너 CUDA 인식 실패")
print(torch.cuda.get_device_name(0))'
    fi
    ;;
  ps|down) "${base[@]}" "$1" ;;
  logs) "${base[@]}" logs --tail=50 ;;
  jobs|watch)
    services=(web ai)
    if [[ -f "$pg_file" ]]; then services+=(worker); fi
    options=(--no-color --tail=500)
    if [[ "$1" == watch ]]; then
      echo "새 업무 로그를 기다립니다. 종료는 Ctrl+C"
      options=(--no-color --follow --tail=0)
    fi
    "${base[@]}" logs "${options[@]}" "${services[@]}" | sed -u -n '/job_id=/p'
    ;;
  qwen)
    "${base[@]}" exec -T web python manage.py shell -c '
from customers.ai_client import call_ai
result = call_ai("/manual/search", {"question":"신용회복 서류를 어떻게 교체하나요?", "ai":True})
if result.get("mode") != "ai":
    raise SystemExit("Qwen 추천 미확인 · " + str(result.get("mode")) + " · GPU, 모델 파일과 로그를 확인하세요.")
print("Qwen 추천 성공", result["results"][0]["id"], "· 예상 항목 M09")' ;;
  test)
    "${base[@]}" exec -T web python manage.py test
    "${base[@]}" exec -T ai python -m unittest discover -s tests ;;
  backup)
    if [[ -f "$pg_file" ]]; then postgres_backup; else sqlite_backup; fi
    ;;
  *) echo 'bash bond-docker.sh pg-init | queue-check | db-info | gpu | cpu | ps | logs | jobs | watch | qwen | test | backup | down'; exit 1 ;;
esac
