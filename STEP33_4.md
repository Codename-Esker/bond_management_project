# STEP 33-4 · Redis와 단일 Celery Worker 상태

STEP 33-3 적용 후 PostgreSQL 환경에서 사용합니다. 미완료 작업을 끝내고 신규 요청을 잠시 멈춘 뒤 실행하세요. monitor-worker는 web과 worker만 다시 만듭니다. AI, DB, Redis, Prometheus는 재시작하지 않습니다.

```bash
python3 bond_step33_4.zip --check
python3 bond_step33_4.zip
bash bond-docker.sh monitor-worker
sleep 15
bash bond-docker.sh pipeline
bash bond-docker.sh test
```

## Prometheus Query에 입력할 항목

|지표|이름|판독 기준|
|---|---|---|
|M07|bond_queue_read_ok|기존 Redis 대기열 조회 성공 1, 실패 0|
|M08|bond_worker_recent_pong|단일 워커의 30초 주기 Docker 검사에서 최근 75초 내 응답을 Redis에 기록했으면 1, 표식이 만료되면 0, Redis 조회 실패 시 생략|
|M09|bond_scan_running|DB에서 RUNNING이고 시작 후 10분 미만인 건수|
|M10|bond_scan_long_wait|DB에서 QUEUED로 60초 이상 540초 미만 경과한 건수|
|보조|bond_scan_stale|QUEUED 540초 이상 또는 RUNNING 10분 이상이나 시작 시각 누락. 실제 장애 확정 건수와 다를 수 있음|
|M11|bond_scan_failure_percent_5m|최근 5분 FAILED 건수 ÷ 종료 건수 × 100. 분모 0이면 값을 제공하지 않음|
|M12|bond_scan_per_minute_5m|최근 5분간 종료된 건수 ÷ 5. 단위는 건/분|
|보조|bond_scan_finished_5m|최근 5분간 DONE, REVIEW, FAILED 합계|

M09와 M10은 저장된 상태 기준입니다. Redis 대기열 길이와 다를 수 있습니다. M08은 직전 응답을 나타내므로 장애가 늦게 표시될 수 있습니다. 바로 확인하려면 bash bond-docker.sh queue-check 를 사용하세요. 단일 워커 구성만 지원합니다.

M11과 M12는 DB 종료시각 기준으로 한 번에 집계합니다. 수집 간격과 경계 보간이 있는 PromQL rate, increase 계산과 차이가 생길 수 있습니다. REVIEW는 종료 건수에만 포함됩니다. 처리량은 실제 종료 빈도이며 최대 처리능력을 뜻하지 않습니다.

업무 확인은 가상 서류의 원본 백그라운드 분석 종료 후 15초가 지나고 5분이 되기 전에 pipeline으로 확인하세요. 종료가 REVIEW 1건뿐이라면 실패율 0%, 처리량 0.20건/분입니다. 10초 수집 간격 사이에 짧은 작업이 끝나면 M09는 계속 0일 수 있습니다.
