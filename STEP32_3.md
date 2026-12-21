# STEP 32-3 원본 재분석 이력

STEP 32-2 PostgreSQL 구성에서 실행 중인 web과 db가 필요합니다. 진행 중인 분석을 끝내고 새 요청을 잠시 중단하세요.
프로젝트 루트에서 순서대로 실행하며 오류가 있으면 중단합니다.

```bash
python3 bond_step32_3.zip
bash bond-docker.sh history-init
bash bond-docker.sh gpu
bash bond-docker.sh test
bash bond-docker.sh history
```

history-init은 PostgreSQL 백업 후 이력 테이블을 추가합니다. pg-init은 다시 실행하지 않습니다.
등록된 가상 서류에서 원본 백그라운드 분석을 실행하고 완료 후 history와 jobs를 비교하세요.

- PostgreSQL customers_scanjob에 작업 ID, 사용자·채권·문서 내부 번호, 요청·시작·종료 시각, 상태와 결과 코드를 보관합니다. 기존 분석은 소급하지 않습니다. 자동 삭제 정책은 없습니다.
- history는 최근 20건의 요청 시각, 작업 ID, 상태, 결과 코드와 경과시간만 출력합니다. 운영자 터미널용입니다.
- queue_ms는 이력 생성 시점부터 워커의 처리 시작까지, processing_ms는 그 시점부터 종료 기록 직전까지, total_ms는 둘의 합계입니다. DB 최종 커밋과 브라우저 조회는 제외합니다. HTTP 202 접수 시간과 구분하세요.
- DONE은 비교 일치, REVIEW는 원본 확인 필요, FAILED는 실패입니다. STALE은 10분 넘게 종료가 확인되지 않은 작업의 조회용 표시이며 재시도하지 않습니다.
- Redis의 화면 결과는 15분 유지됩니다. DB 기록과 Redis 갱신은 별도 작업이므로 연결 장애 시 화면과 이력이 다를 수 있습니다. 자동 승인이나 원본 교체는 하지 않습니다.
