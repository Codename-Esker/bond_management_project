# STEP 33-1 · Prometheus 연결

기준은 main 583639b입니다. 기존 docs/maintenance.md의 STEP 33 복원 안내는 채권 목록 수정용입니다. 이 작업에는 적용하지 마세요.

PostgreSQL 모드에서 프로젝트 루트의 `bash bond-docker.sh monitor`로 Prometheus만 시작합니다. 기존 Django, FastAPI, Redis, DB, Worker는 다시 만들지 않습니다. 이 단계에서는 앱 지표를 추가하지 않습니다.

- `bash bond-docker.sh monitor-check`로 수집 확인
- `bash bond-docker.sh monitor-logs`로 시작 오류 확인
- `bash bond-docker.sh monitor-stop`으로 수집 중지
- http://127.0.0.1:9090/targets 에서 prometheus UP 확인
- 쿼리 화면에서 `up{job="prometheus"}` 값 1 확인

프로젝트의 Compose 파일은 compose.bond.yaml 하나입니다. docker/prometheus.yml은 수집 설정입니다. 10초마다 자체 지표를 수집하며 전용 볼륨 bond_prometheus의 보존 기준은 7일 또는 1GB 중 먼저 도달하는 쪽입니다. 실제 볼륨 크기는 1GB를 넘을 수 있습니다.

PostgreSQL 환경에서 cpu 또는 gpu 명령으로 전체 구성을 시작하면 Prometheus도 시작합니다. SQLite 구성은 유지됩니다. DB 초기화와 마이그레이션은 필요 없습니다.
