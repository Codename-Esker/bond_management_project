# bond-docker.sh에서 로드합니다. STEP 33의 단일 워커와 PostgreSQL 환경 전용입니다.
bond_up() {
    compose up -d --no-build --pull never --no-recreate --wait --wait-timeout 150 "$@"
}

bond_health() {
    local service id state failed=0
    for service in db redis ai web worker prometheus "${grafana_services[@]}"; do
        id=$(compose ps -a -q "$service")
        state=missing
        if [[ -n "$id" ]]; then
            state=$(docker inspect -f '{{if .State.Running}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$id")
        fi
        printf '%-12s %s\n' "$service" "$state"
        if [[ "$state" != healthy ]]; then failed=1; fi
    done
    if (( failed )); then
        echo '서비스 상태 확인 필요 · bash bond-docker.sh start 또는 logs' >&2
        return 1
    fi
    compose exec -T web python manage.py shell -c '
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("SELECT 1")
    if connection.vendor != "postgresql" or cursor.fetchone() != (1,):
        raise SystemExit("DB 확인 필요")
print("PostgreSQL OK")'
    compose exec -T worker python -m config.worker_probe
    python3 docker/check_metrics.py
}

bond_start() {
    echo '기반 서비스 준비 중'
    bond_up db redis ai prometheus
    echo '웹과 워커 준비 중'
    bond_up web worker
    if [[ -s "$grafana_env" ]]; then
        compose up -d --no-deps --no-build --no-recreate --pull missing --wait --wait-timeout 150 grafana
    fi
    bond_health
}

bond_idle() {
    # Prometheus 집계 지연을 피하려고 실제 DB와 Redis를 조회합니다.
    compose exec -T worker python manage.py shell -c '
from customers.models import ScanJob
from config.celery import broker
from redis import Redis
queue = Redis.from_url(broker, socket_connect_timeout=2, socket_timeout=2)
if ScanJob.objects.filter(status__in=["QUEUED", "RUNNING"]).exists() or queue.llen("celery"):
    raise SystemExit("미완료 분석이 있습니다. history와 pipeline을 확인하세요.")'
}

bond_pause_web() {
    if ! bond_idle; then
        echo '작업 중이거나 조회 실패로 중단했습니다.' >&2
        return 1
    fi
    compose stop -t 30 web
    # 새 요청을 차단한 뒤 경계 시점에 접수된 건을 다시 검사합니다.
    if ! bond_idle; then
        echo '종료를 보류하고 웹을 다시 시작합니다.' >&2
        bond_up web
        return 1
    fi
}

bond_stop() {
    bond_pause_web
    compose stop -t 60 worker
    if [[ -s "$grafana_env" ]]; then compose stop -t 30 grafana; fi
    compose stop -t 60 ai prometheus redis db
    echo '서비스 종료 완료 · 컨테이너와 볼륨 유지'
}

bond_lifecycle() {
    [[ "$pg_enabled" == 1 ]] || { echo 'PostgreSQL 설정 파일을 확인하세요.' >&2; return 1; }
    export BOND_AI_TARGET=gpu
    compose config --quiet
    case "$1" in
        grafana) bond_start; python3 docker/grafana/check.py ;;
        start) bond_start ;;
        health) bond_health ;;
        stop) bond_stop ;;
        restart) bond_stop; bond_start ;;
        monitor-worker)
            bond_up db redis ai prometheus
            bond_up worker
            bond_pause_web
            compose up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 150 web worker
            bond_health
            ;;
    esac
}
