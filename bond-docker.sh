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
# 실행 모드별로 필요한 구간만 Compose에 전달합니다.
pg_enabled=0
export BOND_AI_TARGET=ai
if [[ "${1:-}" == gpu ]]; then export BOND_AI_TARGET=gpu; fi

grafana_env="$HOME/.config/bond-step29/grafana.env"
grafana_services=()
compose() {
  local filters=()
  if [[ "$pg_enabled" == 0 ]]; then filters+=(-e '/^# BEGIN PG$/,/^# END PG$/d'); fi
  if [[ "$BOND_AI_TARGET" == ai ]]; then filters+=(-e '/^# BEGIN GPU$/,/^# END GPU$/d'); fi
  if [[ ! -s "$grafana_env" ]]; then filters+=(-e '/^# BEGIN GRAFANA$/,/^# END GRAFANA$/d'); fi
  if (( ${#filters[@]} )); then
    sed "${filters[@]}" compose.bond.yaml |
      docker compose -p bond_step29 --project-directory "$PWD" -f - "$@"
  else
    docker compose -p bond_step29 -f compose.bond.yaml "$@"
  fi
}

source docker/bond/postgres.sh
if [[ -f "$pg_file" ]]; then use_postgres; fi
if [[ "${1:-}" == grafana && "$pg_enabled" == 1 ]]; then
    python3 docker/grafana/check.py init
fi
if [[ -s "$grafana_env" ]]; then grafana_services=(grafana); fi
case "${1:-}" in
  alerts-init|alerts-check|alerts-timing|alerts-fast|alerts-restore)
    [[ "$pg_enabled" == 1 && -s "$grafana_env" ]] || { echo 'Grafana 초기 설정을 확인하세요.'; exit 1; }
    [[ "$(compose port grafana 3000)" == "127.0.0.1:3000" ]] || { echo 'Grafana 실행과 로컬 포트를 확인하세요.'; exit 1; }
    case "$1" in
      alerts-init|alerts-check) python3 docker/grafana/alerts.py "$1" ;;
      *) python3 docker/grafana/timing.py "$1" ;;
    esac
    ;;
  batch-test)
    export BOND_AI_TARGET=gpu
    active=$(docker ps --filter label=com.docker.compose.project=bond_step29 --format '{{.Names}}')
    if [[ -n "$active" ]]; then
      echo '실행 중인 서비스가 있습니다. 업무 종료 후 bash bond-docker.sh stop 을 먼저 실행하세요.' >&2
      exit 1
    fi
    compose run --rm --no-deps --pull never -T --name bond_step29-batch-test ai python -u -m app.batch_test
    ;;
  benchmark|load-test)
    [[ "$pg_enabled" == 1 ]] || exit 1
    export BOND_AI_TARGET=gpu
    compose exec -T web python -u - "$1" < docker/benchmark.py
    ;;
  grafana-refresh)
    [[ -s "$grafana_env" && "$pg_enabled" == 1 ]] || exit 1
    compose up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 150 grafana
    python3 docker/grafana/check.py
    ;;
  grafana-check) [[ -n "$(compose ps -q --status running grafana)" ]] || { echo "Grafana 실행 상태를 확인하세요."; exit 1; }; python3 docker/grafana/check.py ;;
  grafana|start|stop|restart|health|monitor-worker)
    source docker/bond/lifecycle.sh
    bond_lifecycle "$1"
    ;;
  monitor|pipeline|monitor-apps|monitor-check|monitor-logs|monitor-stop)
    [[ "$pg_enabled" == 1 ]] || { echo "PostgreSQL 설정 파일을 확인하세요."; exit 1; }
    case "$1" in
      monitor)
        compose config --quiet
        compose up -d --no-deps --wait --wait-timeout 90 prometheus
        python3 docker/check_metrics.py
        ;;
      monitor-apps)
        compose config --quiet
        # 기존 AI 컨테이너의 GPU 설정을 유지하면서 새 Python 코드를 읽습니다.
        compose restart ai
        compose up -d --no-deps --no-build --force-recreate --wait --wait-timeout 90 web prometheus
        python3 docker/check_metrics.py
        ;;
      pipeline) python3 docker/check_metrics.py && python3 docker/pipeline.py ;;
      monitor-check) python3 docker/check_metrics.py ;;
      monitor-logs) compose logs --tail=40 prometheus ;;
      monitor-stop) compose stop prometheus ;;
    esac
    ;;
  pg-init) init_postgres ;;
  history)
    compose exec -T web python manage.py scan_history
    ;;
  history-init)
    [[ "$pg_enabled" == 1 ]] || { echo "PostgreSQL 설정을 확인하세요."; exit 1; }
    compose exec -T web python manage.py shell -c '
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
executor = MigrationExecutor(connection)
pending = [(m.app_label, m.name) for m, _ in executor.migration_plan(executor.loader.graph.leaf_nodes())]
if connection.vendor != "postgresql" or pending not in ([], [("customers", "0015_scanjob")]):
    raise SystemExit("PostgreSQL 및 미적용 마이그레이션 확인 필요")
'
    postgres_backup
    compose exec -T web python manage.py migrate --noinput
    compose exec -T web python manage.py migrate --check
    ;;
  queue-check)
    compose exec -T redis redis-cli ping
    compose exec -T worker python -m celery -A config.celery:app inspect ping -t 5
    ;;
  db-info)
    compose exec -T web python manage.py shell -c '
from django.db import connection
from customers.models import Customer, Loan, CollectionEntry, CaseScan
print("DB", connection.vendor)
for table in (Customer, Loan, CollectionEntry, CaseScan):
    print(table.__name__, table.objects.count())'
    ;;
  gpu|cpu)
    for file in backend/manage.py ai_service/app/manual/guides.json; do
      [[ -s "$file" ]] || { echo "파일 확인 필요 $file"; exit 1; }
    done
    [[ -f "$pg_file" || ( -w backend && -s backend/db.sqlite3 && -w backend/db.sqlite3 ) ]] || { echo 'DB 쓰기 권한을 확인하세요.'; exit 1; }
    if [[ "$1" == gpu ]]; then
      [[ -d ai_service/models/models--Qwen--Qwen3-4B-Instruct-2507/snapshots ]] || {
        echo 'ai_service/models에서 Qwen 캐시를 찾지 못했습니다. 기본 기능은 bash bond-docker.sh cpu 로 실행하세요.'
        exit 1
      }
    fi
    compose config --quiet
    if [[ ! -f "$pg_file" && ! -f "$HOME/bond_backups/.step29-ready" ]]; then
      sqlite_backup
      touch "$HOME/bond_backups/.step29-ready"
    fi
    compose up --build -d --wait
    compose ps
    if ! compose exec -T web python manage.py migrate --check; then
      echo "DB 점검 실패 · 아래 적용 예정 목록과 README.md의 STEP 29 항목을 확인하세요."
      compose exec -T web python manage.py migrate --plan
      exit 1
    fi
    compose exec -T web python manage.py shell -c '
from customers.ai_client import call_ai
result = call_ai("/manual/search", {"question":"약속금액 중 일부만 입금되면 어떻게 표시되나요?"})
assert result["results"][0]["id"] == "M03", "매뉴얼 응답 확인 필요"
print("Django → FastAPI 연결 성공 · M03")'
    if [[ "$1" == gpu ]]; then
      compose exec -T ai python -c '
import torch
if not torch.cuda.is_available():
    raise SystemExit("컨테이너 CUDA 인식 실패")
print(torch.cuda.get_device_name(0))'
    fi
    ;;
  ps|down) compose "$1" ;;
  logs) compose logs --tail=50 ;;
  jobs|watch)
    services=(web ai)
    if [[ -f "$pg_file" ]]; then services+=(worker); fi
    options=(--no-color --tail=500)
    if [[ "$1" == watch ]]; then
      echo "새 업무 로그를 기다립니다. 종료는 Ctrl+C"
      options=(--no-color --follow --tail=0)
    fi
    compose logs "${options[@]}" "${services[@]}" | sed -u -n '/job_id=/p'
    ;;
  qwen)
    compose exec -T web python manage.py shell -c '
from customers.ai_client import call_ai
result = call_ai("/manual/search", {"question":"신용회복 서류를 어떻게 교체하나요?", "ai":True})
if result.get("mode") != "ai":
    raise SystemExit("Qwen 추천 미확인 · " + str(result.get("mode")) + " · GPU, 모델 파일과 로그를 확인하세요.")
print("Qwen 추천 성공", result["results"][0]["id"], "· 예상 항목 M09")' ;;
  test)
    compose exec -T web python manage.py test
    compose exec -T ai python -m unittest discover -s tests ;;
  backup)
    if [[ -f "$pg_file" ]]; then postgres_backup; else sqlite_backup; fi
    ;;
  *) echo 'bash bond-docker.sh alerts-init | alerts-check | alerts-timing | alerts-fast | alerts-restore | benchmark | load-test | batch-test | grafana-refresh | grafana | grafana-check | start | stop | restart | health | monitor | monitor-worker | pipeline | monitor-apps | monitor-check | monitor-logs | monitor-stop | pg-init | history-init | history | queue-check | db-info | gpu | cpu | ps | logs | jobs | watch | qwen | test | backup | down'; exit 1 ;;
esac
