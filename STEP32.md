# STEP 32-1 · 등록 원본 백그라운드 분석

STEP 31 PostgreSQL 이전을 마친 WSL 개발 환경에서 사용합니다. pg-init을 다시 실행하지 마세요. 별도 마이그레이션은 없습니다. 프로젝트 루트에서 아래 명령을 순서대로 실행하고 오류가 나면 해당 단계에서 멈추세요.

```bash
bash bond-docker.sh backup
python3 bond_step32.zip
bash bond-docker.sh gpu
bash bond-docker.sh ps
bash bond-docker.sh queue-check
bash bond-docker.sh test
```

## 기능 확인

1. 기존 계정으로 로그인해 담당 채권의 채무재조정에서 등록된 가상 서류를 엽니다.
2. 원본 백그라운드 분석을 클릭하고 다른 채권을 조회해 보세요. 열려 있는 입력란의 수정 사항은 먼저 저장하세요.
3. 같은 서류로 돌아오면 작업 상태를 자동 조회합니다. 완료 시 일치한 항목 수 또는 원본 확인이 필요한 항목명이 표시됩니다. 기존 승인값과 서류는 그대로 유지됩니다.
4. bash bond-docker.sh jobs 또는 watch로 같은 job_id의 job_enqueued, worker_start, predict_done, worker_end를 확인합니다. 등록 시 HTTP 202는 접수를 의미합니다. 실제 처리 결과는 worker_end에서 확인합니다.

## 처리 범위

신규 버튼은 이미 등록된 원본을 대상으로 합니다. 새 파일 등록과 교체, 기존 실시간 비교, 수동 승인 흐름은 유지됩니다. 이 기능은 입력창에서 편집한 텍스트를 읽지 않습니다. 원문이 4,000자를 넘거나 공란, 복수 문서, 불일치 등이 있으면 기존 비교 화면에서 원하는 부분을 선택해 확인합니다.

Django의 background_scan은 POST에서 BackgroundScanSerializer로 입력을 검사하고 GET에서 현재 상태를 조회합니다. 요청자와 채권 및 파일 권한을 확인합니다. Redis에는 대기열과 상태가 있고 작업 메시지는 내부 번호만 전달합니다. Celery 워커가 PostgreSQL에서 권한과 원본을 확인하고 FastAPI의 /document/extract 및 /document/compare로 보냅니다. 처리 후에도 권한을 확인합니다. 자동 승인하거나 새 원본을 저장하지 않습니다.

같은 사용자와 서류의 진행 중 작업은 중복으로 등록되지 않습니다. 대기 또는 실행 상태는 각 단계에서 최대 10분, 최종 상태는 15분간 임시 보관합니다. 원문과 추출값은 결과에 보관하지 않습니다. Redis는 디스크에 저장하지 않으므로 재시작할 때 대기 작업과 결과가 사라질 수 있습니다. 이상이 있으면 queue-check와 logs 명령으로 확인하고 다시 분석하세요. DB 볼륨은 삭제하지 마세요.
