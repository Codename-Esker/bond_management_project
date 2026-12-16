# STEP 29 · WSL 로컬 실습용 Docker

STEP 28 적용 후 기존 서버 두 개를 Ctrl+C로 종료하고 Docker Desktop을 실행합니다.
WSL 터미널에서 프로젝트 최상위 폴더로 이동하세요. 가상환경 활성화는 필요 없습니다.
기존 .env.local의 DJANGO_SECRET_KEY와 backend/db.sqlite3가 필요합니다.
가상 고객 자료로만 실습하세요. 개발 서버와 DEBUG를 사용하므로 외부에 공개하지 마세요.

```bash
cd ~/bond_management_project
docker info
docker compose version
bash bond-docker.sh gpu
bash bond-docker.sh qwen
```

첫 빌드에는 인터넷과 GPU 패키지 설치 공간이 필요합니다. 모델은 ai_service/models에서 읽습니다.
이 경로가 없으면 기존 로컬 설치와 모델 다운로드 상태를 확인하세요.
첫 실행 전 DB 사본은 ~/bond_backups/에 한 번 생성됩니다. 이후 필요할 때 backup으로 추가 백업하세요.
두 실행 방식이 같은 DB와 스캔 원본을 사용합니다. Docker에서 변경한 내용은 종료 후에도 남습니다.
DB를 새로 만들거나 자동 마이그레이션하지 않습니다. 기존 로컬 서버와 동시에 실행하지 마세요.

- http://127.0.0.1:8010/ 에서 기존 계정으로 로그인하고 채권과 서류를 확인합니다.
- http://127.0.0.1:8020/health 에서 status가 ok인지 확인합니다. 첫 추론 전 model_loaded는 false가 정상입니다.
- M03은 두 서버 간 키워드 검색 점검입니다. qwen 명령은 실제 추론을 요청하며 M09가 예상됩니다.
- GPU 없이 실행하려면 bash bond-docker.sh down 후 bash bond-docker.sh cpu 를 사용하세요.
  이 모드에서는 규칙 분석과 OCR, 키워드 검색이 가능합니다. AI 확인이 필요한 서류 교체는 보류될 수 있습니다.
- 포트 충돌은 기존 서버 또는 다른 프로젝트의 8010, 8020 사용 여부를 확인하세요.
- GPU 오류는 Docker Desktop의 WSL 2 엔진과 배포판 연동, Windows NVIDIA 드라이버를 확인하세요.
- 기존 WSL 실행으로 돌아갈 때는 down 후 STEP 28의 가상환경 실행 명령을 사용하세요.

| 명령 | 용도 |
|---|---|
| bash bond-docker.sh ps | 상태 |
| bash bond-docker.sh logs | 최근 로그 확인. 공유 전 개인정보 제거 |
| bash bond-docker.sh test | Django와 FastAPI 테스트 |
| bash bond-docker.sh backup | DB 추가 백업 |
| bash bond-docker.sh down | 두 컨테이너 종료 및 제거 |

Docker 전용 패키지 목록은 docker/bond 폴더에 고정했습니다. 의존성을 변경하면 목록도 함께 수정하세요.
소스를 바꾼 뒤에는 gpu 또는 cpu 명령으로 다시 시작하세요. 실행 중인 경우 down을 먼저 실행하세요.

## DB 점검이 실패하는 경우

기존 단계의 미적용 마이그레이션 목록이 표시될 때만 아래 절차를 진행하세요.
컨테이너를 종료한 뒤 백업하고 기존 가상환경에서 목록을 확인합니다.

```bash
bash bond-docker.sh down
bash bond-docker.sh backup
source .venv/bin/activate
source .env.local
python backend/manage.py migrate --plan
```

기존 프로젝트의 예정된 변경이 맞는 경우에만 python backend/manage.py migrate 를 실행하고 다시 시작하세요.
STEP 29 자체에는 새 마이그레이션이 없습니다.
