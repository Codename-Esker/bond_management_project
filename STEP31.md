# STEP 31 · 로컬 실습 DB 이전

STEP 30-6의 fac6bee와 Docker Desktop WSL 환경을 기준으로 합니다. 전환 전후에 동일한 가상 고객을 확인하세요. 실습 중 다른 사용자의 접속과 로컬 Django, 예약 작업 등 DB 쓰기를 중지합니다.

## 최초 한 번

1. 기존 서버에서 bash bond-docker.sh backup 으로 SQLite 백업을 만들고 bash bond-docker.sh down 으로 종료합니다.
2. 프로젝트 루트에서 python3 bond_step31.zip 을 실행합니다. 원본 코드는 ~/bond_backups 아래 별도 폴더에 보관됩니다.
3. bash bond-docker.sh pg-init 으로 빈 PostgreSQL에 데이터를 옮깁니다. 스냅샷을 읽기 전용으로 열고 모든 대상 행과 필드를 대조합니다. 로그인 세션은 옮기지 않으며 마이그레이션 이력은 새 DB에서 생성합니다.
4. 완료 문구와 PostgreSQL 백업 경로가 출력되면 bash bond-docker.sh gpu 로 시작합니다. GPU 없이 사용하려면 cpu 로 시작하세요.
5. bash bond-docker.sh db-info 에서 postgresql과 테이블별 건수를 확인한 뒤 bash bond-docker.sh test 를 실행합니다. 브라우저에서 로그인하고 상담, 약속, 서류 열람과 AI 추천을 점검합니다.

## 이후 운영

- 기존 gpu, cpu, ps, watch, jobs, logs, test, down 명령을 유지합니다. pg-init은 반복하지 않습니다.
- bash bond-docker.sh backup 은 전환 후 실행 중인 db 컨테이너에서 PostgreSQL 덤프를 생성합니다. 기존 SQLite는 전환 시점 상태로 유지되며 새 데이터가 동기화되지 않습니다.
- PG 데이터는 Compose의 bond_pg16 볼륨에 있습니다. db는 호스트 포트를 열지 않습니다. 볼륨 삭제 명령과 Docker Desktop의 볼륨 정리는 피하세요.
- 비밀번호 파일 .env.bond-pg-pending 은 복사 검증 성공 시 .env.bond-postgres 로 바뀝니다. 삭제, 공유, Git 등록을 피하고 .env.local 과 함께 안전하게 별도 보관하세요. 백업 파일에도 고객 자료가 들어 있습니다.
- 전환 후 호스트에서 manage.py로 예전 SQLite에 쓰는 실수를 막았습니다. Docker 실행 스크립트를 사용하세요.
- 기존에 접속한 PostgreSQL이 비어 있지 않다면 복사를 거부합니다. 오류 시 마지막 오류 문구와 실패한 단계만 확인하세요. 비밀번호, 원문, DB 파일은 공유하지 마세요.
- 검증 실패 후 .env.bond-postgres 가 생성되지 않았다면 기존 gpu 명령은 SQLite를 사용합니다. 새 DB에 이미 자료가 있으면 임의로 지우거나 재시도하지 마세요. 성공 후 백업 단계에서만 실패한 경우 db를 유지하고 backup 을 재실행합니다.
- 이전 직후 되돌려야 할 때는 신규 입력을 멈추고 PostgreSQL을 먼저 백업합니다. 전환 후 입력이 있다면 두 DB의 차이를 확인하고 반영하기 전까지 전환 설정을 바꾸지 마세요. 전환 이후 입력이 없을 때만 down 후 .env.bond-postgres 를 안전한 별도 위치로 옮기고 gpu 로 기존 SQLite를 시작할 수 있습니다. 해당 파일을 보관해야 원래 PostgreSQL로 재접속할 수 있습니다.
