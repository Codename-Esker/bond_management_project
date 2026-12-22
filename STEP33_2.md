# STEP 33-2 · Django와 FastAPI 지표 연결

STEP 33-1이 적용된 PostgreSQL 환경에서 진행합니다. 실행 중인 분석이 끝난 뒤 적용하세요. 기존 AI 컨테이너를 재시작하고 web과 prometheus만 재생성합니다. 새 이미지 빌드, DB 초기화 및 마이그레이션은 없습니다. 재시작 직후 Qwen은 다음 추론 요청까지 메모리에 올라오지 않습니다.

```bash
python3 bond_step33_2.zip --check
python3 bond_step33_2.zip
bash bond-docker.sh monitor-apps
bash bond-docker.sh monitor-check
bash bond-docker.sh ps
```

http://127.0.0.1:9090/targets 에서 prometheus, django, fastapi를 각각 확인합니다. Prometheus는 Docker 네트워크의 web:8010/metrics 와 ai:8020/metrics 를 10초마다 조회합니다. PC에서는 각각 127.0.0.1:8010/metrics 와 127.0.0.1:8020/metrics 를 사용하세요.

- up 은 최근 지표 수집의 성공 여부입니다. 업무 처리 성공률은 별도 지표입니다.
- bond_process_cpu_seconds_total 은 각 서버 프로세스의 누적 CPU 시간입니다. 재시작하면 초기화됩니다.
- bond_qwen_loaded 는 모델이 메모리에 올라왔으면 1, 아니면 0입니다. bash bond-docker.sh qwen 성공 후 다음 수집 시점에 확인하세요.

문제 발생 시 bash bond-docker.sh monitor-logs 및 두 앱의 /metrics 응답을 확인하세요. 현재 설정은 로컬 실습용입니다. 문서, 고객, 작업 ID를 지표에 포함하지 않습니다.
