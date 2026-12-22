# STEP 33-5 · WSL에서 서비스 관리

STEP 33-4 적용 후 PostgreSQL, GPU, 단일 워커 구성에서 사용합니다. Docker Desktop이 실행 중이고 기존 이미지와 환경 파일이 필요합니다. 이 명령들은 새 이미지 빌드, DB 마이그레이션, 볼륨 삭제를 수행하지 않습니다.

프로젝트 최상위에서 bash bond-docker.sh 뒤에 다음 명령 중 하나를 붙입니다.

- start — db, redis, ai, prometheus 준비 후 web, worker를 시작하고 health를 실행합니다. 기존 컨테이너를 재사용합니다.
- health — 컨테이너 6개, PostgreSQL 실제 쿼리, 단일 Celery 워커와 Redis 응답, Prometheus 대상 4개를 검사합니다. Qwen 추론 테스트는 qwen으로 별도 실행합니다.
- pipeline — M01~M12 지표를 확인합니다. 재시작 직후에는 다음 수집까지 약 15초 기다려 주세요.
- stop — 웹 중단 전후에 DB의 미종료 분석 및 Redis 기본 대기열을 검사합니다. 워커를 먼저 종료한 다음 기반 서비스를 종료합니다.
- restart — stop 성공 후 start를 수행합니다. AI 프로세스의 모델 캐시와 Redis의 임시 데이터가 초기화됩니다.
- monitor-worker — STEP 33-4 방식으로 웹과 워커를 재생성할 때 사용합니다. 기반 서비스부터 준비합니다.

## 주의사항

stop, restart, monitor-worker 전에는 저장, 파일 업로드, 동기 AI 요청을 마치고 신규 사용을 잠시 멈추세요. 자동 검사는 비동기 문서 분석만 대상으로 합니다. 실행 중인 worker가 없거나 조회 실패 시 종료를 보류합니다. 꺼진 서비스는 start로 먼저 복구하세요. 이전 장애로 QUEUED, RUNNING 기록이 남아 있으면 history와 jobs로 확인하세요. 자동으로 삭제하지 않습니다.

실패 시 bash bond-docker.sh health 및 bash bond-docker.sh logs로 확인하세요. DB 초기화나 볼륨 삭제는 필요하지 않습니다.
