# STEP 33-3 · 원본 재분석 지표

STEP 33-2까지 적용하고 PostgreSQL, Redis, web, ai, worker, prometheus가 실행 중인 환경에서 사용합니다. 진행 중인 분석을 마친 후 실행하세요.

```bash
python3 bond_step33_3.zip --check
python3 bond_step33_3.zip
bash bond-docker.sh monitor-apps
bash bond-docker.sh pipeline
bash bond-docker.sh test
```

AI를 재시작하고 web과 prometheus 컨테이너를 다시 만듭니다. 새 DB 마이그레이션은 없습니다. Django의 /pipeline-metrics를 pipeline 대상으로 추가해 총 4개 대상을 10초 간격으로 수집합니다. 컨테이너는 6개입니다.

|지표|정의|
|---|---|
|M01 bond_scan_requests_total|ScanJob에 기록된 요청 수. 중복 클릭 차단 건은 제외하고 큐 발행 실패 건은 포함합니다.|
|M02 bond_scan_finished_total|DONE, REVIEW, FAILED별 종료 건수. 검토 요청은 실패에 포함되지 않습니다.|
|M03 bond_queue_depth|Redis 기본 celery 큐의 대기 메시지 수입니다. 이미 Worker가 가져간 건은 제외됩니다. 10초 사이에 처리한 작업은 잡히지 않을 수 있습니다. 조회가 실패하면 이 지표를 생략하고 bond_queue_read_ok가 0이 됩니다.|
|M04 bond_scan_wait_seconds|이력 생성부터 Worker 시작까지입니다. 시작 시각이 있는 건만 집계합니다.|
|M05 bond_qwen_inference_seconds|문서 비교 및 매뉴얼 추천의 완료된 Qwen 생성시간입니다. 모델 로딩을 제외하고 기존 추론 함수의 0.01초 단위 값을 사용합니다. 실시간 문서 비교도 포함됩니다. 추론 전에 판정한 문서는 제외합니다.|
|M06 bond_scan_total_seconds|이력 생성부터 종료 기록 직전까지입니다. 종료된 실패 및 검토 건도 포함하며 화면 응답과 최종 DB 커밋은 제외합니다.|

pipeline 명령은 Prometheus가 수집한 값을 표시합니다. M01·02·04·06은 기존 PostgreSQL 원본 재분석 이력을 한 쿼리로 집계합니다. 데이터가 커지면 집계 비용을 점검하세요. M05는 현재 FastAPI 프로세스가 시작된 이후의 값입니다. M04~06은 초 단위 누계와 건수를 저장하고 터미널에서 평균 밀리초로 표시합니다. 이력에 저장된 과거 실패 건도 유지됩니다.

## Prometheus 웹 화면에서 실행할 PromQL

최근 5분의 평균 대기시간, 문서 추론시간, 전체시간을 밀리초로 조회합니다. 해당 구간에 측정 건이 없으면 값이 없을 수 있습니다. 각 줄을 따로 실행하세요.

```promql
1000 * rate(bond_scan_wait_seconds_sum[5m]) / (rate(bond_scan_wait_seconds_count[5m]) > 0)
1000 * rate(bond_qwen_inference_seconds_sum{kind="document"}[5m]) / (rate(bond_qwen_inference_seconds_count{kind="document"}[5m]) > 0)
1000 * rate(bond_scan_total_seconds_sum[5m]) / (rate(bond_scan_total_seconds_count[5m]) > 0)
```

기존 가상 단일 문서의 원본 백그라운드 분석을 한 번 실행합니다. 종료 후 15초 뒤 history와 pipeline을 비교하세요. history는 개별 작업이고 pipeline은 집계입니다. 지표에는 작업 ID, 원문이나 고객 식별자를 넣지 않습니다. 매뉴얼 테스트는 bash bond-docker.sh qwen 명령으로 별도 확인합니다.
