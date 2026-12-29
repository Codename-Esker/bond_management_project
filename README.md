# 채권 관리 시스템

[![Bond CI](https://github.com/Codename-Esker/bond_management_project/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Codename-Esker/bond_management_project/actions/workflows/ci.yml)

## 바로 가기

- [설치와 사용 방법](#start)
- [STEP 39 · GitHub Actions CI 자동화](#ci)
- [업무별 수정 안내](#maintenance)
- [Kubernetes 설정 변경과 점검](#k8s-settings)
- [STEP 17–23 · 채권관리 업무 지원](#ai)
- [STEP 19 · Qwen 한국어 문서 추론](#step19)
- [채권 관리 시스템 · STEP 12](#step12)
- [STEP 16 · 입금 처리 시연](#step16)
- [프로젝트 소개와 포트폴리오 설명](#casebook)
- [단계별 개발 기록](#history)

새 작업은 관련 항목을 갱신하고, 변경 이력은 아래 개발 기록에 추가합니다. AI 실습 명령은 `ai_service/` 기준입니다.

<a id="start"></a>

## 설치와 사용 방법

관리자는 전체 채권에서 정·부담당자를 지정하고 당일 정상화 건수와 직원별 회수액을 확인합니다. 근무자는 배정된 채권을 검색해 문서 출력과 채무재조정 서류 관리를 진행합니다. 가상계좌와 신용보고서에는 모의 데이터를 사용합니다.

[업무별 수정 위치와 STEP 33 복원 방법](#maintenance)

### 업무 흐름과 설계

[STEP 12 프로젝트 소개와 흐름도 6종](#step12) · [입금 처리](docs/step12/02_payment_pipeline.svg) · [담당자별 업무](docs/step12/bond_workflow_diagram.svg)

### 기존 환경 시작과 Django 관리

프로젝트 루트에서 실행합니다. PostgreSQL 전환 후에는 아래 표에서 해당 웹 컨테이너를 선택하세요. WSL에서 직접 실행하는 관리 명령은 다른 DB를 사용할 수 있습니다.

| 환경 | 시작 | 상태 확인 | Django 관리 예시 |
|---|---|---|---|
| Docker Compose | `bash bond-docker.sh start` | `bash bond-docker.sh db-info` 및 `bash bond-docker.sh health` | `docker exec bond_step29-web-1 python manage.py check` |
| 기존 kind와 Compose 통합 | `bash bond-start.sh start` | `bash bond-start.sh check` | `source k8s/common.sh && k exec deployment/bond-pg-web -- python manage.py check` |

두 환경의 PostgreSQL DB는 서로 다릅니다. 위 명령의 `check`를 `migrate --check` 또는 `scan_history`로 바꿔 미적용 마이그레이션이나 작업 이력을 확인하세요. 새 앱 이미지 배포와 기존 19개 패널 갱신은 [별도 절차](#k8s-settings)를 따릅니다.

### WSL에서 처음 실행하기 · 독립 실습용 SQLite

Python 3.12 기준입니다. 이미 소스를 받았다면 프로젝트 폴더에서 가상환경 단계부터 시작하세요.

```bash
git clone https://github.com/Codename-Esker/bond_management_project.git
cd bond_management_project
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

변제계획서 텍스트 추출과 스캔 이미지 인식에 필요한 도구입니다.

```bash
sudo apt update
sudo apt install -y poppler-utils tesseract-ocr tesseract-ocr-kor tesseract-ocr-eng
```

##### 로컬 설정 만들기

프로젝트 최상위에서 한 번 실행합니다. 기존 파일이 있으면 생성을 건너뜁니다. 설정 파일은 Git에서 제외합니다.

```bash
if [ ! -e .env.local ]; then
  (umask 077
   echo 'export DJANGO_DEBUG=1' > .env.local
   python -c 'import secrets; print("export DJANGO_SECRET_KEY=" + secrets.token_urlsafe(64))' >> .env.local)
fi
source .env.local
cd backend
python manage.py check
python manage.py migrate
python manage.py test
```

기존 사용자도 새 키를 설정한 후 다시 로그인하세요. 이전에 공개된 키를 사용한 다른 실행 환경도 각각 교체해야 합니다.

##### 빈 실습 DB 준비

기존 계정과 실습 데이터가 있다면 서버 실행으로 넘어가세요. 아래 명령은 실습 DB에만 사용합니다. seed_demo는 기존 회원번호를 바꿀 수 있고 demo_statement는 입금테스트 채권의 거래 자료를 교체합니다.

```bash
python manage.py createsuperuser --username admin
python manage.py shell -c 'from django.contrib.auth import get_user_model; get_user_model().objects.create_user("cha")'
python manage.py changepassword cha
python manage.py seed_demo
python manage.py seed_credit_reports
python manage.py demo_statement
```

seed_credit_reports의 대상은 2026년 실습 회원번호 1~10번입니다.

##### 서버 실행

새 터미널에서는 매번 아래 순서로 실행합니다.

```bash
cd ~/bond_management_project
source .venv/bin/activate
source .env.local
cd backend
python manage.py runserver 127.0.0.1:8010
```

1. 관리자 계정으로 http://127.0.0.1:8010/admin/ 에서 로그인하고 전체 채권 조회에서 입금테스트 채권의 정담당자를 cha로 지정합니다.
2. 별도 시크릿 창에서 http://127.0.0.1:8010/ 에 cha로 로그인하고 해당 채권을 선택해 채권관리를 엽니다.
3. 실습 DB에서만 두 번째 터미널에 위 서버 실행 절차의 처음 네 줄을 입력한 뒤 `python manage.py demo_statement --paid`를 실행합니다. 새로고침 후 연체 0일, 정상화 1건과 회수액 10만 원을 확인합니다.

### 판단 기준

- 평일 약정은 다음 날부터, 휴일 약정은 다음 영업일부터 달력 일수로 계산합니다. 오늘 대조 자료가 없는 잔액 보유 채권은 입금 확인 대기입니다.
- 연체 7일부터 독촉장, 15일부터 내용증명, 21일부터 기한이익상실 통지서를 검토합니다. 상세 상태와 출력 문서는 같은 함수로 결정합니다. 별도 법조치 검토 표시는 60영업일부터 추가됩니다.
- 정상화는 채권별로 집계합니다. 회수액은 입금 자료 최초 반영 당시 정담당자에게 귀속합니다.
- 개인회생 인식 결과는 원본과 대조해야 합니다. 법원 진행 내용은 외부 사이트 조회 후 캡처해 보관합니다.

### 배포 전 확인

배포 환경에는 별도로 생성한 DJANGO_SECRET_KEY, DJANGO_DEBUG=0, 쉼표로 구분한 DJANGO_ALLOWED_HOSTS를 설정합니다. HTTPS와 보안 쿠키를 사용합니다. TLS 종료 지점과 정적 파일 제공 방식을 확인하고 `python manage.py collectstatic`, `python manage.py check --deploy`를 실행합니다. 하위 도메인의 HTTPS 적용 범위와 HSTS 사전 등록 여부는 도메인 운영자가 결정합니다. 기본 배포 설정에서 W005와 W021 경고가 표시됩니다.

### 채권 상세와 회수관리 (STEP 07-1)

기존 DB를 백업한 뒤 backend에서 `python manage.py migrate`를 실행합니다. 0011은 상담, 담보, 시세 및 담보채권 테이블을 추가합니다. 실습에는 가상 자료만 사용하세요.

- 채권 목록의 이전·다음은 현재 정렬 순서를 따릅니다.
- 상담은 발신 업무를 기준으로 저장합니다. 등록 시점의 서버 시각, 로그인 사용자, 업무번호와 고객 휴대폰번호를 기록합니다. 실제 통화 내역을 수신하지 않습니다.
- 프로젝트 최상위 .env.local에 `export BOND_OFFICE_PHONE='업무번호'`를 넣습니다. 직원별 번호가 있으면 사용자 PK가 3인 경우 `BOND_PHONE_3`이 공용 번호보다 우선합니다. 값을 바꾼 뒤 환경 파일을 다시 적용하고 서버를 재시작하세요.
- 근무자 금일 입금률은 한국 날짜 기준으로 오늘 확인한 정·부담당 채권 중 오늘 입금이 있는 채권의 원대출금 합계를 사용합니다. 담당자가 바뀌면 현재 배정 기준으로 보입니다. 관리자 직원별 회수 실적은 기존 입금 당시 정담당자 기준입니다.
- 대출명에 자동차담보, 차량담보, 차담대가 있으면 차량정보를, 주택담보, 부동산담보, 주담대가 있으면 부동산정보를 표시합니다. 자산별 자료는 해당 채권에만 연결됩니다.
- 차량은 오늘 확인한 매물명과 호가를 출처별로 붙여넣습니다. 한 줄에 한 건씩 만원 단위로 입력합니다. 동일한 출처, 날짜, 설명과 금액은 한 번만 집계합니다. 원 단위 개별 입력도 가능합니다. 자동 수집, 신용기관 조회, 소유권 확인은 지원하지 않습니다.
- 아파트 매매 조회에는 [공공데이터포털](https://www.data.go.kr/data/15126469/openapi.do) 활용 신청 후 .env.local에 MOLIT_API_KEY 환경변수로 일반 인증키(Decoding)를 설정합니다. 지역코드와 계약월로 요청 후 법정동, 단지명, 전용면적 ±0.5㎡로 비교합니다. 거래 해제 표시를 제외합니다. 월별 조회 결과는 저장하지 않습니다. 등록한 KB시세 및 최근 90일 직접 등록한 실거래 비교와 분리합니다.

### 변제계획 검토 (STEP 10)

기존 DB를 백업하고 backend에서 `python manage.py migrate`로 0013을 적용합니다. 이전 스캔의 원본과 인식값은 보존되지만 자동 승인하지 않습니다. 실습에는 가상 자료만 사용하세요.

1. 정·부담당자가 채무재조정 → 개인회생에서 원본을 등록하고 원본 대조 및 검토를 엽니다.
2. 월 변제금, 변제기간, 횟수, 총액을 대조한 후 승인 요청을 누릅니다. 월 변제금과 횟수의 곱이 총액과 다르면 메모를 작성합니다.
3. 관리자는 전체 채권 조회 → 변제계획 승인 대기에서 요청을 승인하거나 사유와 함께 반려합니다. 관리자가 원본을 직접 대조해 승인할 수도 있습니다.
4. 승인값만 채권 목록·상세의 개인회생 항목에 표시합니다. 대출잔액·연체일수·입금자료는 변경하지 않습니다. 기존 승인본은 새 서류 등록 또는 반려 시 유지됩니다. 승인 취소는 적용값만 해제하며 이전 승인본을 자동 복원하지 않습니다.

문서 전체의 명시적 항목을 읽습니다. 채권자별 배분액을 식별하거나 단계별 변제표를 재구성하지 않으므로 반드시 원본과 대조하세요.

### 외부 자료와 전화 앱 연결 (STEP 11)

채권 상세의 ☎ 버튼은 휴대폰번호를 확인한 뒤 기본 전화 앱으로 전달합니다. tel 링크를 처리할 수 있는 앱이 필요합니다. 발신 회선은 앱에서 선택하세요. 화면에 표시되는 업무번호 설정은 발신 회선을 제어하지 않습니다. 통화 연결과 상담내용은 자동 저장되지 않습니다. 실습용 번호에는 발신하지 마세요.

관리자는 채권 상세에서 **입금자료 가져오기**를 열 수 있습니다. 은행 API 연결 없이 프로젝트용 JSON 파일을 반영합니다. 가상 데이터만 사용하세요. 파일 자체의 진위는 검증하지 않으므로 출처를 확인한 자료만 사용하세요.

1. 입금테스트 고객에서 예시 JSON을 내려받습니다. 기존 모의 미납액이 있으면 그 금액의 입금 한 건을 파일에 추가합니다. 다운로드만으로 DB는 바뀌지 않습니다.
2. 파일을 선택하고 미리보기를 눌러 신규 거래, 전체 약정과 적용 후 예상 상태를 확인합니다.
3. 체크 후 10분 안에 반영합니다. 연체 계산 및 회수 통계에 사용하며 대출잔액은 직접 변경하지 않습니다.

##### 파일 형식 예시

최대 256KB의 UTF-8 JSON입니다. 아래 날짜와 채권 번호는 형식 설명용입니다. loan_id는 회원번호와 별개인 채권 상세의 숫자 ID이며 첫 연결에 필수입니다. 시간대 포함 확인 시각과 거래별 고유 ID, 원 단위 양의 정수가 필요합니다.

```json
{
  "loan_id": 123,
  "account": "SAMPLE-VA-123",
  "checked_at": "2026-12-14T10:30:00+09:00",
  "complete": true,
  "charges": [{"id": "fee-1", "due": "2026-12-01", "amount": 100000}],
  "deposits": [{"id": "deposit-1", "posted": "2026-12-14", "amount": 100000}]
}
```

화면에서는 기존 약정이나 거래를 누락·수정한 파일을 거부합니다. 기존 명령행 import_statement와 demo_statement는 전체 자료를 교체할 수 있으므로 데모 초기화 시 주의하세요.

### 당사 대출 상세와 모의 신용정보조회 (STEP 11-1)

기존 DB를 백업하고 backend에서 `python manage.py migrate`를 실행해 0014를 적용합니다.

- **채권 정보 → 자세히**에서 선택한 계약의 상환조건과 승인된 개인회생 정보, 고객의 최근 저장 점수, 약정별 충당액과 실제 입금 거래를 확인합니다. 동일 회원의 다른 계약은 로그인 사용자가 조회할 수 있는 계약만 표시합니다. 이 화면을 열어도 신용조회 이력은 생성되지 않습니다.
- **신용정보조회**는 고객 단위의 모의 보고서를 열고 열람자, 열람시각, 점수 자료 및 타기관 잔액·계약 수를 기록합니다. 직전 점수 기준일과 비교하며 이전 기준일의 보고서 열람 기록이 있으면 잔액·건수 증감도 표시합니다. 근무자는 본인의 열람 기록만, 관리자는 해당 고객의 전체 담당자 중 최근 10건을 볼 수 있습니다. 실제 NICE·KCB에 연결하지 않습니다.
- 기존 계약에 없는 계약번호, 금리, 총회차는 Django 관리자에서 입력할 수 있습니다. JSON 약정 행에 원 단위 정수 principal과 interest를 함께 제공하면 두 값의 합이 amount와 같은지 검사합니다. 구분 자료가 없으면 추정하지 않습니다. 기존 약정은 웹 가져오기에서 변경할 수 없습니다.
- 선택 사항으로 `python manage.py seed_report_demo --owner cha`를 실행하면 DEMO-REPORT 실습 고객과 계약 2건, 모의 점수 2회, 타기관 대출 3건, 모의 입금 16건을 생성합니다. 기존 회원을 수정하지 않으며 재실행해도 데모를 덮어쓰지 않습니다. 모의 입금도 기간별 통계에 포함됩니다. 자료 기준일이 지난 후에는 입금 확인 대기로 표시될 수 있습니다.
- 기존 2026년 실습 회원용 `python manage.py seed_credit_reports`는 1~10번 중 4번을 제외한 모의 보고서에 예시 점수 이력을 보충합니다. 실습용 DB에서만 실행하세요.

<a id="k8s-settings"></a>

## Kubernetes 설정 변경과 점검

### STEP 37 · 기존 통합 환경의 버전 갱신

1. 문서 처리 작업을 마치고 아래 백업 절차를 수행합니다. 웹 시작 시 Django 마이그레이션이 실행되며 Pod 교체 중 잠시 중단될 수 있습니다.
2. 변경 내용을 검토해 직접 커밋합니다. 배포 대상에 미커밋 변경이 있으면 중단됩니다. 로컬에 기반 이미지 `bond_step29-web:latest`와 복원할 버전의 Docker 이미지를 유지하세요.
3. `bash bond-k8s.sh release`로 업무 워커, PostgreSQL 웹, 설치된 실습 워커 순서로 갱신합니다. 웹만 갱신할 때는 `bash k8s/pg/run.sh update`를 사용합니다. 두 경로 모두 같은 PostgreSQL 설정과 BOND_IN_COMPOSE, BOND_REDIS를 사용합니다. 기본 SQLite 웹은 `bash bond-k8s.sh deploy`로 별도 배포합니다.
4. 출력되는 대상별 이전 리비전과 복원 명령을 기록합니다. 커밋과 기반 이미지 ID 앞 12자리씩으로 태그를 만듭니다. Docker, 단일 kind 노드, 준비된 Pod의 이미지 참조를 플랫폼별 매니페스트와 구성 ID까지 대조합니다. 노드에 없을 때만 로드합니다. 같은 태그에 다른 이미지가 있으면 중단하므로 기존 이미지를 보존하고 빌드 출처와 태그부터 확인하세요.
5. 수집이 시작되면 기존 기본 19개 화면은 `python3 k8s/monitor/dashboard.py upgrade`로 한 번 갱신합니다. 수정한 화면은 먼저 내보내세요. UID와 폴더를 유지하면서 배치와 워커 패널을 갱신하고 이력 패널을 추가합니다. 미등록 환경은 `bash bond-start.sh start`로 등록합니다. `bash bond-start.sh check`로 수집과 20개 패널을 확인합니다.

### 장애 감지와 복구

- 업무와 실습 워커 응답은 각각 75초간 유효합니다. 상태 이력의 1은 정상, 0은 미응답, -1은 지표 누락, 2는 구버전 직접 응답입니다. 업무 미응답은 `bash k8s/document/run.sh logs`와 대기열을, 지표 누락은 Prometheus 수집 대상, 웹 버전과 Redis를 확인합니다. 실습 워커 단독 장애는 업무 경보에서 제외합니다.
- STEP 36 워커를 복원하면 스크립트가 해당 Pod 주소를 Redis에 등록합니다. 새 웹은 역할별 표식이 만료되면 그 주소로 직접 질의합니다. 공용 응답으로 정상 판정하지 않습니다. 수동 복원이나 구버전 Pod 교체 후에는 `bash k8s/monitor/run.sh check`로 주소를 다시 등록하고 다음 수집 후 재확인하세요. 웹까지 STEP 36으로 내리면 역할별 지표가 누락됩니다.
- 기존 Bond-Discord 연락처의 Message에 `python3 docker/grafana/alerts.py discord-template` 출력을 붙여 넣고 미리보기 후 저장합니다. Webhook과 수신 경로는 유지합니다. 장애 시 원인과 점검 항목, 해제 시 해제 내용이 나옵니다. 수집 중단은 별도로 확인하세요. 기존 Bond Operations 35 폴더도 인식하며 새 폴더 이름은 Bond Operations입니다.
- `bash bond-docker.sh alerts-check`와 `python3 docker/grafana/alerts.py k8s-check`로 평가를 확인합니다. 신규 환경에서만 연락처와 지표를 준비하고 `bash bond-docker.sh alerts-init`, `python3 docker/grafana/alerts.py k8s-init`으로 누락 규칙을 추가합니다. 업무 워커 미응답, Redis 조회 실패, 지표 누락은 각각 1분 지속 후 평가하며 수집과 발송 지연이 더해집니다.
- 실제 중지 실험은 별도 복제한 테스트 클러스터에서만 진행합니다. 대상이 원래 1개이고 작업이 없으며 시험용 Discord로 연결됐는지 확인하세요. `kubectl --context kind-bond-fault-test -n bond scale deployment/bond-pg-worker --current-replicas=1 --replicas=0` 후 경보와 실습 워커 상태를 확인합니다. 즉시 `kubectl --context kind-bond-fault-test -n bond scale deployment/bond-pg-worker --replicas=1`로 복구하고 업무 응답, 수신 메시지와 대기열을 다시 확인합니다.

### 부분 배포 실패와 이전 버전 복원

실패 시 검증 완료 목록과 적용을 시도한 대상별 이전·현재 리비전이 표시됩니다. 성공한 변경은 남아 있습니다. DB 마이그레이션 호환성을 확인하고 출력 순서대로 `bash bond-k8s.sh history bridge` 등으로 이력을 확인하세요. 업무 워커의 이전 정상 리비전이 3일 때만 `bash bond-k8s.sh rollback bridge 3`을 실행합니다. 대상은 bridge(업무 워커), pg(업무 웹), queue(실습 워커), web(기본 웹)입니다.

복원에는 원래 Deployment의 ReplicaSet, 참조 ConfigMap, 이미지와 Secret이 필요합니다. 롤백 검증 후 복원된 Pod 템플릿을 kubectl의 마지막 적용 기록에 동기화합니다. 동기화 실패 시 다음 apply 전에 실제 리비전과 적용 기록을 확인하세요. DB, PVC, Secret과 Grafana 설정은 복원 범위에서 제외됩니다.

### AI 문서 확인과 DB 백업

- `bash k8s/document/run.sh inspect`는 AI 연결과 기존·수정 PDF를 DB 변경 없이 검사합니다. `bash k8s/document/run.sh test`는 실습 데이터를 기록하므로 격리 환경에서만 실행하고 `bash k8s/document/run.sh history`로 결과를 확인하세요.
- Compose는 `bash bond-docker.sh db-info`에서 PostgreSQL을 확인한 뒤 `bash bond-docker.sh backup`을 실행합니다. Kubernetes의 bond_lab은 아래처럼 별도로 백업합니다.

```bash
(
  set -eu
  source k8s/common.sh
  umask 077
  mkdir -p "$HOME/bond_backups"
  file=$(mktemp "$HOME/bond_backups/bond_lab-XXXXXXXX.dump")
  k exec deployment/bond-pg36 -- pg_dump -U postgres -d bond_lab -Fc > "$file"
  k exec -i deployment/bond-pg36 -- pg_restore --list < "$file" > /dev/null
  echo "백업 목록 확인 완료 $file"
)
```

목록 확인은 실제 복원 성공을 보장하지 않습니다. 별도 검증 서버의 빈 DB bond_restore에 연결된 환경에서만 `pg_restore --exit-on-error --no-owner --no-privileges -d bond_restore "$file"`을 실행하세요. file에는 백업 경로를 지정합니다. 원본과 고객·채권·문서 작업 건수, 대표 레코드와 Django 마이그레이션 이력을 대조합니다. PDF 등 DB 외부 파일은 별도로 보관합니다.

### 변경할 파일

| 변경할 내용 | 먼저 확인할 파일 |
|---|---|
| 클러스터 설정, 버전 배포와 실행 이미지 검증 | [common.sh](k8s/common.sh), [release.sh](k8s/release.sh), [verify_image.py](k8s/verify_image.py) |
| 기본 웹과 PostgreSQL 웹의 차이 | [web/web.yaml](k8s/web/web.yaml), [pg/web.yaml](k8s/pg/web.yaml) |
| 공통 DB 연결값 | [postgres-env/kustomization.yaml](k8s/postgres-env/kustomization.yaml) |
| 분석 워커와 실습용 워커 | [bridge/worker.yaml](k8s/bridge/worker.yaml), [queue/worker.yaml](k8s/queue/worker.yaml) |
| 역할별 응답과 경보 | [worker_probe.py](backend/config/worker_probe.py), [pipeline_metrics.py](backend/customers/pipeline_metrics.py), [alerts.py](docker/grafana/alerts.py) |

DB 설정은 이름이 web 또는 worker인 컨테이너에만 연결합니다. 비밀번호는 Secret에 유지합니다. Python 파일과 DB 환경값은 Kustomize가 내용에 따라 ConfigMap 이름을 바꾸므로 배포 시 변경된 Pod가 교체됩니다. 복원용 이전 ConfigMap은 자동 삭제하지 않습니다.

`kubectl kustomize k8s/pg` 등으로 설정을 미리 볼 수 있습니다. 미리보기의 `build-required`는 배포 시 실제 태그로 대체됩니다. 개별 YAML을 직접 적용하지 마세요. 최초 실습 구축은 기존 단계별 스크립트를 사용합니다. [첫 실습 파일](k8s/test/deployment.yaml)에 bond 네임스페이스 선언이 포함됩니다. 클러스터 없이 검증하려면 kubectl과 PyYAML이 있는 환경에서 `python3 k8s/test_release.py`를 실행합니다.

<a id="ci"></a>

## STEP 39 · GitHub Actions CI 자동화

[Bond CI](.github/workflows/ci.yml)는 `main` 대상 Pull Request(PR)와 `main`, `feature/step39-ci` 브랜치의 Push에서 실행됩니다. 일반 기능 브랜치는 Push만으로 실행되지 않으며 `main` 대상 PR을 열면 검사가 시작됩니다. 같은 브랜치의 연속 Push나 같은 PR의 연속 갱신은 이전 실행을 취소합니다. Push와 PR 검사는 별도로 실행됩니다.

GitHub 호스팅 Ubuntu 24.04에서 Python 3.12로 네 작업을 병렬 실행합니다. 저장소 권한은 읽기 전용이며 배포 단계는 없습니다. 의존성 파일별로 pip 다운로드 캐시를 사용합니다.

| 작업 | 검사 내용 | 제한 시간 |
|---|---|---|
| quality | Git 관리 Python 및 Bash 파일 문법, `git diff --check`로 변경 줄 공백과 충돌 표시 확인 | 5분 |
| django | `docker/bond/web.txt`, 임시 PostgreSQL 16, 시스템 검사, 미생성 마이그레이션 검사, 전체 테스트 | 15분 |
| fastapi | `docker/bond/ai.txt`, CPU에서 모델과 OCR 호출을 모의 처리하는 전체 unittest | 10분 |
| monitoring | Grafana 모의 테스트와 ResourceWarning 검사 후 `requirements-dev.txt`와 kubectl 내장 Kustomize로 Kubernetes 설정 검사 | 10분 |

### PR 개발 절차와 main 보호 규칙

1. 작업 브랜치에 변경사항을 Push하고 `main` 대상 PR을 엽니다.
2. PR의 **Checks**에서 필수 검사 `quality`, `django`, `fastapi`, `monitoring`을 확인합니다. 실패하면 해당 단계의 로그에서 첫 오류를 찾고 수정 후 같은 브랜치에 Push해 재검사합니다.
3. 네 검사가 모두 통과하면 PR을 병합하고 **Actions → Bond CI**에서 `main` 실행 결과를 확인합니다. [수동 실행](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)은 **Run workflow**에서 브랜치를 선택합니다.

`main`은 PR을 통한 병합을 요구하며 강제 Push와 브랜치 삭제를 제한합니다. 개인 프로젝트이므로 필수 승인 인원은 0명입니다. 검사에 실패한 PR의 실제 병합 차단은 아직 실험하지 않았습니다.

### CI 검증 이력

| 검증 항목 | 실행 결과 |
|---|---|
| 최초 CI 실행 | [통과](https://github.com/Codename-Esker/bond_management_project/actions/runs/52415052270) |
| 의도적인 테스트 실패 | [실패 감지 성공](https://github.com/Codename-Esker/bond_management_project/actions/runs/52417532373) |
| Git revert 후 재검사 | [정상 복구](https://github.com/Codename-Esker/bond_management_project/actions/runs/52452597219) |
| PR 자동 검사 | [통과](https://github.com/Codename-Esker/bond_management_project/actions/runs/52457374695) |
| `main` 병합 후 전체 테스트 | [통과](https://github.com/Codename-Esker/bond_management_project/actions/runs/52460998543) |

`fa06a25` 커밋에서 Django 139개, FastAPI 59개, Grafana 13개, Kubernetes 7개로 총 **218개**가 통과했습니다. CI는 전체 테스트를 자동 탐색하므로 이후 테스트 수는 달라질 수 있습니다.

### 로컬 검증과 CI의 차이

로컬의 `bash bond-docker.sh test`는 실행 중인 Compose 웹과 AI 컨테이너를 사용합니다. CI는 작업마다 환경을 새로 만들고 Django 키를 실행 중에 생성합니다. 운영 환경 파일, 기존 DB, Redis 서버가 필요하지 않습니다. Grafana 서버나 Discord에 연결하지 않으며 실제 클러스터도 생성하지 않습니다.

프로젝트 루트에서 kubectl과 개발 의존성을 준비한 뒤 다음 명령으로 monitoring 작업을 재현할 수 있습니다.

```bash
python3 -m pip install -r requirements-dev.txt
python3 -B -W error::ResourceWarning -m unittest discover -s docker/grafana -v
python3 -B k8s/test_release.py
```

**GPU에서 실제 Qwen 추론, OCR 도구를 사용한 문서 판독, Discord 수신, DB 복원과 배포는 별도로 검증해야 합니다.**

<a id="maintenance"></a>

## 업무별 수정 안내

VS Code에서 Ctrl+P를 누르고 파일명을 입력한 뒤 Ctrl+F로 아래 함수나 문구를 찾습니다. Python 업무 파일은 대부분 `backend/customers/`에 있습니다.

| 바꾸고 싶은 내용 | 먼저 볼 파일 | 찾을 위치 |
|---|---|---|
| 채권 검색 항목과 표시 이름 | [portfolio.py](backend/customers/portfolio.py) | SEARCH_FIELDS, OWNER_FIELDS |
| 검색 입력값과 선택 번호 검사 | [serializers.py](backend/customers/serializers.py) | PortfolioSearchSerializer, OpenLoansSerializer |
| 누가 어떤 채권을 볼 수 있는지 | [access.py](backend/customers/access.py) | assigned_loans |
| 배정 가능한 직원 | [access.py](backend/customers/access.py) | employees |
| 정·부담당자 중복 금지 및 일괄 변경 | [portfolio.py](backend/customers/portfolio.py) | update_owners |
| 표의 열과 선택 버튼 | [portfolio.html](backend/templates/customers/portfolio.html) | 조회 목록, updateSelection |
| 연체일과 업무 단계 | [collections_rules.py](backend/customers/collections_rules.py) | payment_status, overdue_status |
| 오늘 회수액과 정상화 건수 | [daily_recovery.py](backend/customers/daily_recovery.py) | daily_recovery |
| 기간별 회수 통계 | [statistics.py](backend/customers/statistics.py) | PeriodForm, summarize |
| AI 상태 확인 간격과 안내 문구 | [background.js](backend/static/js/background.js) | pollInterval, labels |
| AI 작업 상태와 만료 시간 | [scan_jobs.py](backend/customers/scan_jobs.py) | transition, RESULT_TTL |
| 원본 비교 결과와 검토 기준 | [tasks.py](backend/customers/tasks.py) | compare_original |

예를 들어 검색창의 ‘대출명’을 ‘상품명’으로 바꾸려면 SEARCH_FIELDS의 한글 표시만 수정합니다. 표 머리글도 바꾸려면 portfolio.html의 대출명도 함께 수정합니다. 검색 키인 product는 유지합니다.

새 열을 추가할 때는 해당 화면의 Python 조회문에서 `.only(...)`에 필요한 필드가 들어 있는지 확인합니다. 누락하면 행마다 추가로 데이터베이스에 접근할 수 있습니다.

### 수정 후 확인

Docker 서비스가 실행 중인 프로젝트 최상위 폴더에서 `bash bond-docker.sh test`를 실행합니다. Django와 AI 양쪽에 OK가 표시되는지 확인합니다. [채권 목록 테스트](backend/customers/test_portfolio.py)는 선택 순서, 권한, 부분 변경 방지와 조회 횟수를 검증합니다.

화면을 바꿨다면 가상 자료로 전체 선택 → 한 건 해제 → 채권관리 → 뒤로 가기 순서로 선택 건수를 확인합니다. AI 분석 중 다른 탭으로 이동하면 상태 조회만 쉬고 서버 작업은 계속됩니다. 결과는 완료 후 15분간 보관됩니다.

### STEP 33 변경 되돌리기

> 아래 복원 절차는 문서 통합 이전 STEP 33 당시의 기록입니다. 현재 작업 폴더에서는 실행하지 마세요.

기준 버전은 `d49e6e6`입니다. 이 작업 PC의 숨김 폴더 `.rollback/`에 원본 코드 ZIP과 변경 패치가 있습니다. DB, 비밀 설정, 설치 라이브러리와 AI 모델은 ZIP에 포함되지 않습니다.

현재 작업을 별도 보관한 뒤 프로젝트 최상위에서 아래 첫 명령으로 충돌을 확인합니다. 오류가 나오면 중단하고 이후 수정한 부분을 비교합니다. 두 번째 명령은 이번 코드와 문서 변경을 되돌리며 새로 만든 이 안내서와 채권 목록 테스트 파일도 제거합니다. 실행 중인 서비스에는 기존 배포 절차로 반영합니다.

```bash
git apply --reverse --check .rollback/step33.patch
git apply --reverse .rollback/step33.patch
bash bond-docker.sh test
```

기준 버전만 별도 폴더에서 열어 보려면 다음 명령을 사용합니다.

```bash
python3 -m zipfile -e .rollback/2026-12-17-before-step33-d49e6e6.zip /tmp/bond-step33-original
```

<a id="ai"></a>

## STEP 17–23 · 채권관리 업무 지원

Django와 분리해 실행하는 로컬 FastAPI 실습 서버입니다. 규칙 분석과 로컬 Qwen 비교 분석을 지원합니다. 웹 서버는 모델을 내려받거나 DB에 기록하지 않습니다. 인증이 없는 로컬 실습용이므로 가상 자료만 사용하고 외부에 공개하지 마세요.

### WSL 실행

프로젝트 루트에서 Python 3.12 기준으로 실행합니다. 기존 Django 서버는 별도 터미널에 둡니다.

```bash
cd ai_service
### 최초 설치 시 uv가 필요합니다. 기존 .venv312는 그대로 사용합니다.
if [ ! -d .venv312 ]; then
    uv venv --python 3.12 --seed .venv312
fi
source .venv312/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m uvicorn app.main:app --host 127.0.0.1 --port 8020
```

[실습 화면](http://127.0.0.1:8020/) · [상태](http://127.0.0.1:8020/health) · [API](http://127.0.0.1:8020/docs)

### 검증 순서

1. 변제계획서 분석에서 예시를 실행합니다. 월 30만 원 × 36회와 총액이 일치합니다. 당사 배정액은 근거가 없어 확인이 필요합니다.
2. 36회를 35회로 바꾸면 불일치가 표시됩니다. 변제기간은 변제횟수로 추정하지 않습니다.
3. 업무 매뉴얼 검색에서 예시 질문을 실행하고 자료 제목을 확인합니다. 주차장 위치를 검색하면 결과가 없습니다.

### 구현 범위

- app/main.py에서 요청 형식과 API 경로를 관리합니다.
- app/document/service.py는 지원하는 문서 제목과 한 줄에 한 항목으로 적은 텍스트만 읽습니다. 금액은 양의 정수와 원 단위를 사용합니다. 총액 비교는 동일 금액을 매회 납입하는 예시에 한정합니다. 중복 항목은 비워 두며 모든 추출 결과는 검토 대상입니다.
- app/manual/service.py는 가상 교육자료 3건을 키워드로 검색해 본문을 그대로 반환합니다. 실무 규정이나 법률 안내로 사용하지 마세요.
- 승인·저장, 벡터 검색은 후속 단계입니다. 모델과 내부 자료는 각각 models/와 data/에 두고 Git에서 제외합니다.

### STEP 18 · 설치 환경 확인

WSL의 기본 Python이 3.14이면 고정된 pydantic-core 2.33.2 설치가 실패할 수 있습니다. AI 서버는 Python 3.12로 구성합니다. 기존 서버가 실행 중이면 새 터미널에서 확인하세요.

```bash
cd ~/bond_management_project/ai_service
source .venv312/bin/activate
python -m pip check
python check_env.py
```

torch와 huggingface-hub는 모델 설치 전에는 없어도 됩니다. GPU 조회는 드라이버에서 제공하는 정보만 읽습니다. CUDA 추론 가능 여부는 모델 설치 단계에서 별도로 검증합니다. 기존 .venv는 삭제하지 않아도 됩니다.

### STEP 20 · 로컬 Qwen 비교 분석

처음 설치하는 경우 [STEP 19](#step19)로 가상 문서 추론을 먼저 확인하세요. 기존 서버는 Ctrl+C로 중지합니다. ai_service 폴더에서 실행하세요.

```bash
source .venv312/bin/activate
python -m unittest discover -s tests -v
python -m uvicorn app.main:app --host 127.0.0.1 --port 8020 --workers 1
```

1. [실습 화면](http://127.0.0.1:8020/)에서 예시를 그대로 두고 **AI 비교 분석**을 선택합니다. 제목은 변제계획서 한 줄로, 전체 입력은 4,000자 이내로 작성합니다.
2. 첫 요청에서만 models/ 캐시를 읽어 GPU에 올립니다. 다시 분석하면 모델 재사용이 표시됩니다. 생성 시간에는 최초 로딩 및 대기 시간이 포함되지 않습니다.
3. 규칙과 AI 결과가 다르거나 둘 다 비어 있으면 원문 확인 대상으로 표시합니다. 두 값이 같아도 원문 대조가 필요합니다. 총액 검산은 규칙 추출값 기준입니다.
4. 36회를 35회로 바꾸고 총액은 유지하면 규칙 검산에 불일치가 표시됩니다. 실제 GPU 동작은 이 수동 검증에서 확인합니다. 자동 테스트는 모델을 대체해 실행합니다.

POST /document/compare 에 {"text":"변제계획서\n월 변제금 300,000원"} 형식으로 전송합니다. /health의 model_loaded는 첫 로딩 전에는 false입니다. GPU가 없거나 캐시가 없으면 규칙 분석 버튼을 사용할 수 있습니다. 서버를 중지하면 모델이 해제됩니다.

### STEP 21 · PDF와 이미지에서 원문 추출

WSL에서 아래 명령으로 도구를 준비합니다. STEP 20의 가상환경과 모델을 재사용합니다.

```bash
cd ~/bond_management_project/ai_service
source .venv312/bin/activate
sudo apt update
sudo apt install -y poppler-utils tesseract-ocr tesseract-ocr-kor tesseract-ocr-eng
python -m pip install -r requirements.txt
python -m unittest discover -s tests
python -m uvicorn app.main:app --host 127.0.0.1 --port 8020 --workers 1
```

1. 실습 화면의 변제계획서 분석에서 가상 PDF, PNG, JPG 중 하나를 선택하고 텍스트 추출을 누릅니다. 성공하면 기존 입력문이 바뀝니다.
2. PDF는 쪽별로 텍스트를 추출한 뒤 한글이 두 글자 이상 붙어 있지 않은 쪽에 OCR을 적용합니다. 머리글만 읽히는 등 내용이 빠지면 PDF 전체 OCR을 선택해 다시 추출하세요.
3. 선택한 원본 열기에서 숫자와 누락 여부를 확인하고 잘못 읽은 글자를 직접 수정하세요. 원문 제목은 변제계획서 단독 행이어야 합니다.
4. 규칙 분석 또는 AI 비교 분석을 실행합니다. 두 방법 모두 같은 추출문을 사용하므로 OCR 오독이 있어도 두 값이 같을 수 있습니다.

가상 자료 전용입니다. 파일당 10MiB, PDF 20쪽, 단일 이미지 2천만 화소, 추출문 30,000자, AI 비교 4,000자까지 지원합니다. 초과분을 자동으로 자르지 않습니다. 서버 임시 파일은 요청 처리 후 정리합니다. 담당자 승인이나 DB 저장 기능은 포함하지 않습니다.

API는 POST /document/extract에 파일 바이트를 그대로 전송합니다. 강제 OCR은 ?force_ocr=true를 사용합니다.

### STEP 22 · 법원 문서 유형별 분석

실습 화면에서 법원 문서 분석 → 가상 문서 7종 → 예시 불러오기를 선택합니다. 기존 입력문은 교체됩니다. 선택 상자는 예시를 불러오는 용도로만 사용합니다. 실제 판별 기준은 원문의 독립된 제목 줄입니다.

| 제목 | 사건번호 외 추출 항목 |
|---|---|
| 변제계획서 | 월 변제금, 변제횟수, 총 변제예정액, 당사 배정액 |
| 개인회생 개시결정문 | 법원명, 개시결정일, 신고기간 |
| 개인회생 인가결정문 | 법원명, 인가일, 결정 내용 |
| 채권자 목록 | 채권자명, 채권번호, 원금, 이자 |
| 파산선고 결정문 | 법원명, 선고일, 결정 내용 |
| 지급명령 | 법원명, 청구금액, 원금, 이자 |
| 가압류 결정문 | 법원명, 결정일, 청구금액, 대상 재산 |

- 규칙 분석은 한 줄에 한 항목인 실습 양식을 읽습니다. AI 비교는 같은 유형의 항목을 Qwen에 요청해 원문 대조 후보를 보여 줍니다. 날짜는 연-월-일로 표시하고 금액은 원 단위입니다. 변제계획서에만 월 변제금과 횟수 검산을 표시합니다.
- 인식 가능한 제목이 없으면 UNSUPPORTED, 여러 번 나타나거나 사건번호가 반복되면 AMBIGUOUS를 반환하고 GPU 호출을 건너뜁니다. 제목이 없는 페이지나 표의 모든 혼합 사례를 감지하지는 못합니다.
- 채권자 목록은 한 건씩 입력하세요. 여러 채권자의 표는 아래 STEP 23에서 처리합니다. 자동 승인 및 저장은 지원하지 않습니다. 실제 문서의 법적 효력은 판정하지 않습니다.
- 지급명령 예시에서 규칙 분석과 AI 비교 분석을 순서대로 누릅니다. 원금 120만 원과 이자 5만 원을 확인한 뒤 제목 줄에 가압류 결정문을 별도 줄로 추가하면 분리 안내가 나옵니다.

### STEP 23 · 당사 채권 찾기

FastAPI 실습 화면에서 **당사 배정 · 복수 채권**을 선택하고 **예시 불러오기**를 누릅니다. 일반 문서는 기존 방식으로 분석합니다.

1. 가상금융 002를 규칙 분석합니다. 입력문 5행의 원금 200만 원, 이자 5만 원, 월 5만 원, 36회, 총 180만 원을 대조합니다.
2. 채권번호를 비우면 002와 003 중 번호를 요청합니다. 003은 월 10만 원과 총 360만 원입니다. 다른 회사의 001로 바꾸면 결과를 표시하지 않습니다.
3. 002에서 36회를 35회로 변경하면 불일치가 표시됩니다. 계산값으로 원문을 덮어쓰지 않습니다. 균등한 회차만 검산하며 단계별 변제는 원문 확인이 필요합니다.
4. AI 비교 분석은 선택한 한 행과 표 제목 또는 해당 항목 묶음만 로컬 Qwen으로 보냅니다. 회사 선택 자체와 총액 검산은 규칙으로 처리합니다.

파일을 바꾸면 기존 선택이 초기화됩니다. 추출 후 당사 채권 찾기를 켜고 가상 회사명을 입력하세요. 공백을 뺀 회사명 전체와 앞자리 0을 포함한 번호로 비교합니다. 제목은 채권자 목록 또는 변제계획서 한 건만 지원합니다.

표는 채권자명과 채권번호를 필수로 포함하고 한 행에 한 건씩 작성합니다. 열 구분은 | 또는 탭 또는 공백 두 칸 이상입니다. 다른 형식은 채권자명으로 시작하는 한 줄 한 항목의 묶음을 반복합니다. 예시는 아래와 같습니다.

```text
채권자 목록
채권번호 | 채권자명 | 원금 | 이자 | 월 변제금 | 변제횟수 | 총 배정액
002 | 가상금융 | 2,000,000원 | 50,000원 | 50,000원 | 36회 | 1,800,000원
```

금액은 원, 횟수는 회를 붙입니다. 누락값은 -로 표시하세요. 마지막 행 뒤에 다른 표나 설명이 붙으면 분리하고, OCR로 표 구분이 사라졌다면 원본과 대조해 수정하세요. 문서 간 결합, 자동 합산 및 실거래 반영은 하지 않습니다.

POST /document/allocation 요청 항목은 text, company, number(선택 문자열), ai(기본 false)입니다. 자동 테스트는 실제 GPU 호출을 대체해 검증합니다.

<a id="step19"></a>

## STEP 19 · Qwen 한국어 문서 추론

Python 3.12 가상환경과 NVIDIA GPU를 사용하는 WSL용 실습입니다. STEP 18에서 사용하던 ai_service 폴더에서 실행하세요. 별도 서버 실행은 필요하지 않습니다.

```bash
source .venv312/bin/activate
python -m pip install -r requirements-gpu.txt
python -m pip check
python -m unittest discover -s tests
python run_qwen.py
```

CUDA를 먼저 확인한 뒤 공개 모델 Qwen/Qwen3-4B-Instruct-2507을 models/에 캐시합니다. 원본 가중치를 다운로드한 뒤 메모리에 올릴 때 4비트로 변환합니다. 첫 실행은 다운로드 시간이 걸립니다. 다운로드가 끊기면 같은 명령으로 다시 시도하세요.

실습용 변제계획서 한 건만 사용합니다. 사건번호, 월 변제금, 횟수, 총액, 당사 배정액을 원문 기준으로 비교합니다. 당사 배정액은 자료에 없어서 null이어야 합니다. 실패 시 프로그램에 표시된 오류와 가상 문서 결과를 확인하세요. 단일 예제 통과는 실무 정확도를 보장하지 않습니다.

GPU 할당량은 PyTorch 텐서 기준이고 생성 시간에는 가중치 다운로드 및 로딩이 포함되지 않습니다. FastAPI는 계속 규칙 기반으로 동작하며 이 단계에서는 DB를 수정하지 않습니다.

<a id="step12"></a>

## 채권 관리 시스템 · STEP 12

[검증한 코드 8b7a655](https://github.com/Codename-Esker/bond_management_project/tree/8b7a6551203803f79cb32243dfca295853c66f61) · 2026년 12월 14일 · 개인 프로젝트

### 입금 한 건이 연체 상태와 회수 통계에 반영되는 과정

![입금 파일 검증과 약정별 충당, 거래별 집계](docs/step12/02_payment_pipeline.svg)

관리자가 모의 가상계좌 파일을 등록하면 기존 자료와 대조해 중복 거래와 누락을 검사합니다. 미리보기 후 담당자나 자료가 바뀌면 다시 확인해야 합니다.

예를 들어 미납 약정금 10만 원에 4만 원과 6만 원이 나누어 들어오면 입금 거래는 두 건, 정상화된 채권은 한 건입니다. 회수액은 거래별로 합산하고, 대출 원금은 채권별로 한 번만 집계합니다. 담당자를 바꿔도 과거 실적이 이동하지 않도록 입금 자료를 처음 반영할 때의 정담당자를 기록합니다.

### 업무별 설계

| 업무 | 구현 내용 |
|---|---|
| 검색과 배정 | 관리자는 정·부담당자를 지정합니다. 근무자는 서버에서 담당 범위를 확인한 뒤 선택한 채권을 열 수 있습니다. |
| 계약과 신용 | 당사 계약별 미납 내역과 타기관 모의 채무를 분리했습니다. |
| 문서 | 당일 입금 미확인 시 판정을 보류합니다. 프로젝트 기준으로 연체 7일·15일·21일에 각각 독촉장·내용증명·기한이익상실 통지서를 미리 봅니다. |
| 채무재조정 | PDF 텍스트 추출과 Tesseract OCR을 사용합니다. 변제계획서는 근무자 검토와 관리자 승인 후 표시합니다. |
| 법적조치 | 사건별 다음 기일과 진행 상태 변경 이력을 관리합니다. |
| 회수 통계 | 담당자별 회수액과 직전 기간 대비 증감을 확인합니다. |

### 제작 단계별 원본

이전 도식은 작성 시점의 구현을 보여 줍니다. 중간 점검표의 테스트 수와 남은 작업은 당시 기준입니다.

| 자료 | SVG | Mermaid |
|---|---|---|
| 입금 검증과 집계 | [STEP 12](docs/step12/02_payment_pipeline.svg) | — |
| 관리자와 근무자 업무 | [업무 분기](docs/step12/bond_workflow_diagram.svg) | [원본](docs/step12/bond_workflow.mmd) |
| 입금과 연체 처리 | [정상화 판정](docs/step12/bond_payment_diagram.svg) | [원본](docs/step12/bond_payment.mmd) |
| 사용자와 입금 흐름 | [로그인부터 회수 집계까지](docs/step12/bond_workflow.svg) | — |
| 초기 설계 | [업무 처리도](docs/step12/bond_pipeline.svg) | — |
| 중간 코드 검토 | [개발 현황](docs/step12/bond_status_20261214.svg) | — |

### 검증과 시연 범위

Python 3.12, Django 5.2.20, Django REST Framework 3.16.1, SQLite 환경에서 시스템 검사와 모델 변경 검사를 완료하고 자동 테스트 53건을 통과했습니다.

은행 자료와 NICE·KCB 조회 결과는 모의 데이터입니다. 전화는 기기의 전화 앱으로 연결되고, 문서는 담당자가 확인 후 인쇄합니다.

<a id="step16"></a>

## STEP 16 · 입금 처리 시연

2026년 12월 15일에 [검증한 코드](https://github.com/Codename-Esker/bond_management_project/tree/6798902729761848c621929b27423c2dbe983049)로 가상 고객 한 명의 입금을 처리했습니다. Django 테스트 56개가 통과했고 시스템 검사와 모델 변경 검사에서도 문제가 없었습니다.

### 시연 준비

[설치 안내](#start)에 따라 가상환경과 설정을 준비합니다. 기존 업무 데이터와 분리된 실습용 복사본에서만 진행하세요. 아래 명령은 DEMO-VA-001의 기존 약정과 입금을 교체하므로 실제 자료가 있는 DB에서는 실행하지 마세요.

빈 실습 DB에서 프로젝트 최상위 폴더를 열고 실행합니다. 관리자 계정이 있으면 createsuperuser를 건너뜁니다.

```bash
source .venv/bin/activate
source .env.local
cd backend
python manage.py migrate
python manage.py createsuperuser
python manage.py demo_statement
python manage.py runserver 127.0.0.1:8010
```

### 입금 전후 비교

1. [로그인](http://127.0.0.1:8010/) 후 관리자로 DEMO-BANK를 선택합니다. 약정일은 실행일 기준 전월 10일이므로 연체일수는 시연일에 따라 달라집니다.
2. **입금자료 가져오기 → 입금테스트용 JSON 내려받기**를 누릅니다. 이 파일에는 미납액 10만 원에 해당하는 모의 거래 한 건이 들어 있습니다.
3. 내려받은 파일을 선택하고 **미리보기**를 누릅니다. 신규 입금 1건, 추가 회수액 100,000원, 예상 상태 미납 없음 0일을 확인합니다.
4. 확인란을 선택하고 10분 안에 **입금자료 반영**을 누릅니다. 방금 저장한 같은 파일을 다시 미리보기 하면 “이미 반영한 자료입니다.”가 표시됩니다.
5. 채권 상세와 전체 조회, 회수 통계를 차례로 확인합니다. 아래 수치는 실습 채권 한 건만 있는 경우입니다.

| 확인 항목 | 반영 전 | 반영 후 |
|---|---:|---:|
| 연체일수 (시연일 기준) | 35일 | 0일 |
| 대출잔액 | 1,000,000원 | 1,000,000원 |
| 당일 회수액 | 0원 | 100,000원 |
| 정상화 채권 | 0건 | 1건 |

### 발표 멘트

“이 고객은 약정금 10만 원을 납입하지 않아 35일 연체된 상태입니다. 관리자가 입금 파일을 올리면 저장하기 전에 예상 상태를 확인할 수 있습니다. 반영 후에는 연체일수가 0일로 바뀝니다. 같은 파일을 다시 올려도 회수액은 한 번만 집계됩니다. 최초 대출금액 100만 원 대비 입금액은 10%입니다. 이 화면은 약정 미납 해소를 보여 주며 대출 원금 잔액을 자동 차감하지 않습니다.”

실제 은행 송금이나 외부 신용조회는 수행하지 않았습니다. 접근 권한은 자동 테스트로 확인했으며 이번 브라우저 시연은 관리자 입금 흐름에 한정했습니다.

<a id="casebook"></a>

## 프로젝트 소개와 포트폴리오 설명

### 이력서용 프로젝트 소개

Django로 채권 조회·담당자 배정·입금 대조·회수 실적 집계를 연결한 개인 프로젝트를 개발했습니다. 확정 입금을 오래된 약정 회차부터 충당해 연체 여부를 계산하고, 입금 자료를 처음 반영한 시점의 담당자를 기록해 재배정 후에도 직원별 회수 실적을 추적할 수 있도록 했습니다.

**역할** | 업무 흐름 설계, 데이터 모델링, Django 백엔드와 근무자·관리자 화면 구현, 시나리오 검증<br>
**기술** | Python, Django ORM·Templates, SQLite, JavaScript, Tesseract OCR, Poppler<br>
**개발 환경·설계 자료** | VS Code, WSL, Figma용 편집 시안

### 프로젝트에서 해결한 문제

채권의 현재 담당자와 입금을 확인했을 때의 담당자는 다를 수 있습니다. 현재 담당자만 기준으로 합산하면 담당자를 바꾼 뒤 과거 입금까지 새 담당자의 실적으로 집계됩니다. 채권에는 현재의 정·부담당자를 저장하고, 확정 입금에는 처음 반영할 때의 담당자 정보를 따로 보존했습니다. 그래프는 정담당자 한 명에게 금액을 귀속하고 입금 목록에는 두 담당자를 모두 표시합니다.

### 화면별 업무 흐름

| 화면 | 사용자가 하는 일 | 시스템의 처리 |
|---|---|---|
| 로그인·채권 조회 | 회원번호·이름·대출명·주민번호 앞자리 중 필요한 조건으로 검색하고 정·부담당자를 필터링 | 관리자는 전체 채권, 근무자는 정·부담당으로 배정된 채권을 조회합니다. 주민번호 뒷자리는 마스킹합니다. |
| 근무자 화면 | 조회 결과를 체크해 채권관리를 열고 왼쪽 목록에서 고객을 전환 | 선택한 채권의 금액·잔액·약정일·연체 상태와 고객 연락처·은행 정보를 표시합니다. 기본 식별정보는 읽기 전용이며 연락정보는 별도 수정 창에서 저장합니다. |
| 신용정보 조회 | 고객의 채무 상태 확인 | 모의 신용보고서에 저장된 금융기관별 잔액·연체액을 표시합니다. |
| 문서발송 | 연체 단계에 맞는 문서의 수신인·주소·금액 확인 | 7일 이상 독촉장, 15일 이상 내용증명, 21일 이상 기한이익상실 통지서 중 가장 높은 해당 단계의 양식을 채워 미리보기·인쇄·PDF 저장을 지원합니다. 실제 우편 발송은 구현 범위 밖입니다. |
| 채무재조정 | 개인회생·파산·신용회복별 사건번호와 서류 관리 | 법원·신용회복위원회 조회 링크를 제공하고, 조회 결과 캡처와 원본 서류를 사건별로 보관합니다. 개인회생 변제계획서의 인식값을 채권 상세에 표시합니다. |
| 관리자 화면 | 선택한 채권의 담당자를 지정하고 당일 입금 결과 확인 | 각 역할에 직원 지정·기존 배정 유지·미배정을 적용합니다. 당일 확정 입금, 정상화 채권 수, 정담당자별 회수액을 집계합니다. |

### 데이터와 처리 기준

| 데이터 | 설계에서 맡은 역할 |
|---|---|
| Customer · MemberSequence | 고객과 연도별 회원번호 발급 순번을 관리합니다. 연도가 바뀌면 새 연도 순번으로 발급합니다. |
| Loan | 고객 한 명이 여러 채권을 보유할 수 있습니다. 금액·약정·상환 조건과 정·부담당자는 채권 단위입니다. |
| AccountStatement | 채권 전용 가상계좌, 대조 시각, 전체 약정 회차와 확정 입금 목록을 연결합니다. 거래 ID와 자료 시각을 검사하고 동일 자료의 재반영을 구분합니다. |
| Adjustment · CaseScan | 채권별 조정 유형·사건번호와 첨부 원본·캡처·변제정보 인식값을 연결합니다. |
| DemoCreditReport · DemoExternalDebt | 고객별 모의 신용보고서와 기관별 채무 항목을 관리합니다. |

1. **자료 수신과 대조** — 모의 가상계좌 JSON을 가져와 금액·거래 ID·대조 시각을 검증합니다. 당일 입금 자료가 아직 없으면 ‘입금 확인 대기’를 표시합니다.
2. **연체 판단** — 확정 입금액을 오래된 회차부터 충당해 최초 미납 회차를 찾습니다. 평일 약정일이 지나면 다음 날부터, 약정일 자체가 주말·공휴일이면 다음 영업일부터 연체일수를 계산합니다. 시작 후에는 달력 일수를 사용합니다.
3. **당일 회수 판단** — 기존 연체 회차 금액과 당일 입금 전후의 누적액을 비교합니다. 당일 입금으로 연체분을 모두 충당하면 ‘정상화’, 남으면 ‘연체 잔여’입니다. 거래는 개별 표시하고 정상화 건수는 채권별로 합산합니다.
4. **서류 인식** — 텍스트 PDF는 Poppler로 페이지별 텍스트를 추출합니다. 스캔 이미지 또는 한글 텍스트가 부족한 페이지는 한국어 OCR을 거칩니다. 월 변제금·기간·횟수·총액을 항목명과 단위로 추출하고, 값이 충돌하면 비웁니다. 인식값에 ‘원본 대조 전’을 표시합니다.

### 검증 사례

| 시나리오 | 확인한 결과 |
|---|---|
| 근무자가 다른 직원의 채권 상세에 직접 접근 | 서버에서 배정 범위를 검사해 접근을 차단했습니다. |
| 조회 목록에서 두 채권 선택 후 상세 고객 전환 | 왼쪽에 선택한 두 건을 유지했습니다. |
| 테스트 채권의 미납 회차 10만 원에 10만 원 입금 | 당일 정상화 1건과 회수액 10만 원을 확인했습니다. |
| 입금 반영 후 담당자 교체 및 같은 거래 재반영 | 첫 반영 당시 담당자의 회수액을 유지하고 동일 입금을 중복 집계하지 않았습니다. |
| 부담당자만 변경하거나 양쪽 모두 미배정 처리 | 지정한 역할만 변경했고 동일 직원을 두 역할에 지정하는 요청은 차단했습니다. |

### 면접에서 설명할 수 있는 구현 결정

“현재 담당자를 기준으로 회수액을 합산하면 재배정 후에 이미 처리한 입금의 귀속까지 바뀝니다. 그래서 채권의 현재 배정과 입금 자료를 처음 확인한 시점의 담당자를 구분했습니다. 테스트 채권에 10만 원을 입금한 뒤 담당자를 바꾸고 자료를 다시 반영해도 원래 담당자의 실적이 유지되는지 확인했습니다.”

※ 검증 수치는 모의 데이터의 결과입니다. 외부 은행 실시간 연동이나 신용평가사 실조회, 법원 사건 자동 수집을 전제로 하지 않습니다.


### 포트폴리오 페이지별 설명

### 채권 관리 시스템
가상계좌의 입금 한 건을 근무자의 연체 처리와 관리자의 회수 실적까지 연결한 Django 웹 앱

##### 처리 대상은 채권, 조회 범위는 담당자
고객을 검색한 뒤 여러 채권을 골라 한 화면에서 처리합니다. 관리자가 배정을 변경하면 근무자가 볼 수 있는 채권도 달라집니다. 입금 확인 시점의 담당자는 거래에 따로 기록합니다.

##### 검증 사례   ·   미납 10만 원 → 확정 입금 10만 원
모의 거래 반영 후 연체일수 0일, 정상화 채권 1건, 정담당자 회수액 10만 원을 확인했습니다. 같은 입금을 다시 반영하거나 담당자를 교체해도 기존 실적의 귀속을 유지했습니다.


### 로그인부터 회수 집계까지
화면을 따라가는 경로와 입금 자료가 처리되는 경로는 채권 상세와 관리자 화면에서 만납니다.

근무자 — 로그인 · 권한 확인 → 검색 · 체크 선택 → 채권 상세
가상계좌 자료 — 전체 거래 자료 반영 → 약정과 입금 대조 → 업무 화면 반영
관리자 — 전체 채권 조회 → 입금 당시 담당자 기록 → 당일 회수 집계

### 채권 검색과 근무자 작업 화면
검색 결과에서 처리할 채권만 골라 열고, 상세 화면 안에서 고객을 전환하도록 구성했습니다.

##### 목록과 상세 사이의 반복 이동 줄이기
왼쪽에는 회원번호·이름·대출금액·잔액을 한 줄로 두고 각 열 제목으로 정렬합니다. 오른쪽에는 채권정보와 고객정보를 위아래로 배치하고, 각 영역 안의 값은 가로로 읽도록 했습니다.

| 사용자 동작 | 화면 반응 | 데이터·권한 처리 |
|---|---|---|
| 조건 하나로 검색 | 회원번호·이름·대출명·주민번호 앞자리 | 여러 조건을 넣으면 교집합 조회 |
| 체크 후 채권관리 | 선택한 건만 왼쪽 목록에 표시 | 다른 채권을 열 때도 현재 권한 재검사 |
| 고객 식별정보 확인 | 읽기 전용 · 주민번호 뒷자리 마스킹 | 수정 창에서 연락처·주소·은행 정보 편집 |
| 신용정보 열람 | 기관별 잔액과 연체 여부 확인 | 고객별 모의 신용보고서와 연결 |

### 입금 확인과 연체일수 계산
대조 시각과 확정 입금 내역을 먼저 확인한 뒤, 미납 약정이 남은 채권에 연체일수를 표시합니다.

| 순서 | 입력 또는 판단 기준 | 처리 결과 |
|---|---|---|
| 자료 검증 | 완전 대조 표시 · 계좌 · 시각 · 금액 | 중복 거래 ID, 미래 시각 등의 입력 거부 |
| 회차별 충당 | 기한이 도래한 약정을 오래된 순으로 정렬 | 누적 입금을 빼서 최초 미납 회차 식별 |
| 연체 기산 | 평일 약정일이 지나면 다음 날부터 계산 | 휴일 약정은 다음 영업일부터 시작 |
| 당일 상태 | 당일 대조 자료가 없으면 확인 대기 | 기산 이후에는 달력 일수로 누적 |
##### 날짜 예시   ·   토요일 약정, 월요일이 영업일인 경우
입금이 계속 확인되지 않으면 월요일이 연체 1일째, 화요일이 2일째입니다. 미납 회차를 전부 충당하면 연체일수는 0이 됩니다. 대출 원금 잔액은 별도로 관리합니다.


### 연체 문서 선택과 출력
대상 여부, 양식 결정, 고객정보 대입, 인쇄 전 확인을 한 흐름으로 구성했습니다.

7일 이상 독촉장, 15일 이상 내용증명, 21일 이상 기한이익상실 통지서. 수신 정보·미납 금액·대조 시각을 미리보기에서 확인한 뒤 인쇄합니다.

### 채무재조정과 변제계획서 인식
사건번호, 조회 당시의 화면, 제출 서류 원본을 같은 채권과 조정 유형에 묶었습니다.

##### 사건 조회와 기록 보관
개인회생·파산은 법원 사건검색, 신용회복은 신용회복위원회로 연결합니다. 조회 결과 화면을 이미지로 붙여넣고 접수일과 함께 보관해 당시 확인한 내용을 다시 열 수 있습니다.

| 자료 | 처리 방법 | 근무자가 확인할 결과 |
|---|---|---|
| 텍스트 PDF | Poppler로 페이지별 본문을 읽음 | 한글 텍스트에서 명시된 항목과 단위 탐색 |
| 스캔 이미지 | Tesseract 한국어·영어 OCR 적용 | 월 변제금·기간·횟수·총액 추출 시도 |
| 값이 불분명할 때 | 같은 항목에 서로 다른 수치면 비워 둠 | 원본과 인식 결과를 함께 열어 대조 |
| 채권 상세 | 최신 인식 결과를 개인회생 란에 연결 | ‘자동 인식 · 원본 대조 전’으로 표시 |

### 관리자 배정과 당일 회수 실적
현재 업무를 담당하는 직원과 입금을 확인했을 때의 담당자를 별도로 관리합니다.

| 업무 | 설계 결정 | 업무상 효과 |
|---|---|---|
| 담당자 일괄 변경 | 각 역할에 기존 유지·직원 지정·미배정 | 부담당자만 바꿔도 정담당자 유지 |
| 권한 검증 | 정·부담당 동일인 금지, 관리자 요청 확인 | 근무자의 직접 배정 요청 차단 |
| 거래 귀속 | 입금 자료 첫 반영 시 두 담당자 보존 | 재배정 뒤에도 과거 회수 실적 유지 |
| 일별 대시보드 | 입금은 거래별, 정상화는 채권별 집계 | 한 채권의 복수 입금으로 인한 건수 중복 방지 |
##### 집계 예시   ·   한 채권에 미납 약정 100,000원
같은 날 40,000원과 60,000원이 확정되면 입금은 2건, 정상화 채권은 1건입니다. 회수액 100,000원은 입금 반영 당시 정담당자 기준으로 집계하고 부담당자는 기록에 표시합니다.


### 핵심 데이터 구조와 검증 결과
업무 규칙을 모델·처리 함수·화면으로 나눠 두고, 권한과 금액이 바뀌는 경계를 검증했습니다.

| 구현 위치 | 데이터 관계 또는 규칙 | 확인한 동작 |
|---|---|---|
| models.py | 고객 1명 → 여러 채권 → 채권별 전용 계좌 | 고객 식별과 채권 단위 처리 분리 |
| portfolio.py · views.py | 정·부담당 배정 범위에서 목록·상세 조회 | 다른 직원의 채권 접근 차단 |
| import_statement.py | 거래 ID 및 전체 자료 시각 검사 | 같은 입금 재반영 시 중복 집계 방지 |
| daily_recovery.py | 당일 입금 전후의 미납 금액 비교 | 10만 원 입금 후 정상화 1건 확인 |
| plan_reader.py | 사건 → 원본 파일 → 항목별 변제 정보 | 실습 PDF에서 금액·기간 추출 확인 |
##### 구현 환경과 데이터 범위
Django·SQLite 기반 개인 프로젝트입니다. 가상계좌 자료와 신용보고서는 모의 데이터이며, 법원 진행사항은 공식 사이트에서 확인한 결과를 캡처해 보관합니다.


<a id="history"></a>

## 단계별 개발 기록

> 아래는 각 버전 당시의 기록입니다. 이전 ZIP 설치 명령은 현재 프로젝트에서 실행하지 마세요. 작업 환경과 버전에 따라 실행 절차가 다릅니다.

<details>
<summary>STEP 36-7-2 · Prometheus 수집 대상 두 개 추가</summary>

<a id="step36-7-2"></a>

## STEP 36-7-2 · Prometheus 수집 대상 두 개 추가

로컬 kind-bond-dev의 bond 전용입니다. 프로젝트 루트에서 실행합니다.

- bash k8s/monitor/run.sh deploy — 전용 Nginx를 배포하고 기존 Prometheus 컨테이너에 kind 네트워크를 추가합니다. 노드의 31037 포트로 두 지표 경로에 접근합니다. Windows 호스트에 새 포트를 게시하지 않습니다. kind 네트워크의 다른 컨테이너에서도 지표에 접근할 수 있습니다. 두 경로의 응답 확인 후 docker/prometheus.yml에 작업을 추가하고 HUP으로 다시 읽습니다.
- bash k8s/monitor/run.sh check — 기존 4개와 신규 2개 및 전용 워커 응답을 점검합니다. 공용 Redis 표식은 개별 워커의 응답을 보장하지 않습니다.
- bash k8s/monitor/run.sh remove — 추가한 작업과 프록시만 제거합니다. 이번에 처음 연결한 kind 네트워크를 해제하려면 제거 후 docker network disconnect kind bond_step29-prometheus-1 을 실행합니다.

신규 job은 k8s-django와 k8s-pipeline입니다. 새 업무 지표 이름 앞에는 k8s_가 붙습니다. 기존 Compose의 monitor-check는 계속 4개만 확인합니다. Prometheus 컨테이너를 재생성하면 추가 네트워크 연결이 사라지므로 deploy를 다시 실행하세요. 기존 알림과 Grafana 패널은 유지합니다. Metrics API 및 Pod CPU·메모리, Grafana 전용 화면은 이후 단계에서 다룹니다.

</details>

<details>
<summary>STEP 36-6-4 · PDF 비교 함수 성능</summary>

<a id="step36-6-4"></a>

## STEP 36-6-4 · PDF 비교 함수 성능

WSL 프로젝트 루트에서 python3 k8s/bench/compare.py 를 실행합니다. STEP 36-6-3의 수정 PDF 2개, Compose 워커와 AI, Kubernetes bond-pg-worker가 필요합니다.

두 워커 컨테이너에서 각각 별도 프로세스로 같은 compare_original 함수를 호출합니다. 전체 시간은 PDF 추출 요청부터 Qwen 대조와 판정까지입니다. 컨테이너 진입, Django 시작, 브라우저, 큐 및 PostgreSQL은 제외합니다. 같은 GPU를 공유하므로 다른 AI 작업은 잠시 피하세요. 배포 설정과 업무 DB는 변경하지 않습니다. 공유 AI 로그와 추론 지표에는 예열 포함 18건이 추가될 수 있습니다.

A는 모든 필드 일치, B는 당사 배정액 확인이 기대값입니다. 예열 2건 이후 문서와 실행 순서를 바꿔 환경당 8건을 순차 실행합니다. 불일치하면 중단합니다. 작업 ID로 같은 AI 서버 로그에 기록된 모델 재사용과 추론 시간을 확인합니다. 나머지 시간은 각 호출에서 추론 시간을 뺀 추정치의 중앙값입니다. 네트워크, 추출, 서버 대기, 반올림 등이 포함됩니다. 소규모 비교이므로 전체 배포 방식이나 동시 처리량의 우열을 확정하지 않습니다.

</details>

<details>
<summary>STEP 36-6-3 · 등록 PDF 비동기 분석 검증</summary>

<a id="step36-6-3"></a>

## STEP 36-6-3 · 등록 PDF 비동기 분석 검증

기존 36-6-2 연결을 유지한 상태에서 WSL 프로젝트 루트에서 실행합니다.

- bash k8s/document/run.sh test — 가상 문서 A와 B를 순서대로 요청합니다. 첫 실행 때 bond_lab에 비밀번호 로그인이 불가능한 실습 직원 1명, 가상 고객 1명, 채권과 개인회생 건 및 PDF 각 2개를 추가합니다. 이 자료는 남습니다. 같은 자료로 다시 실행하면 작업 이력이 추가됩니다. 실습 계정이나 서류를 변경하면 재사용을 중단합니다.
- bash k8s/document/run.sh history — Kubernetes PostgreSQL 최근 작업 20건
- bash k8s/document/run.sh logs — Kubernetes 업무 워커 로그

Django 테스트 클라이언트가 웹 Pod 내부에서 실습 직원으로 background_scan 엔드포인트를 호출합니다. 브라우저 로그인, 파일 업로드 화면, OCR 정확도는 검증 범위 밖입니다. 기존 자료를 수정하거나 승인하지 않습니다. 문서 원본은 CaseScan, 상태와 결과 코드 및 시간은 ScanJob, 화면용 상세 메시지는 Redis에 저장됩니다. 실제 개인정보를 사용하지 마세요.

A의 기대값은 DONE / MATCH, B는 REVIEW / CHECK_ORIGINAL 및 당사 배정액 확인입니다. 모델과 규칙이 같아도 승인 전 원본 대조가 필요합니다. 요청별 Qwen 실행은 Compose AI 로그에서 동일한 job_id의 predict_done으로 확인합니다.

</details>

<details>
<summary>STEP 36-6-2 · Django와 Celery에서 Compose FastAPI 공유</summary>

<a id="step36-6-2"></a>

## STEP 36-6-2 · Django와 Celery에서 Compose FastAPI 공유

기존 STEP 36-5의 bond-pg-web과 STEP 36-6-1의 k8s/ai/probe.py를 사용합니다. 가상 데이터용 로컬 실습입니다.

1. 8050 포트 포워딩을 Ctrl+C로 종료합니다. 진행 중인 업무가 없는 상태에서 프로젝트 루트에서 bash k8s/bridge/run.sh deploy 를 실행합니다.
2. PostgreSQL 표식과 ai 주소를 확인한 뒤 전용 워커를 추가합니다. 기존 웹의 환경 변수를 바꾸므로 웹 Pod가 교체됩니다. 원래 웹의 시작 명령은 migrate를 실행합니다. Compose 설정과 PVC는 변경하지 않습니다.
3. bash k8s/bridge/run.sh check 로 재측정합니다. 큐 접수부터 결과 수신까지 측정하며 브라우저 시간은 포함하지 않습니다. 점검 작업은 웹 Pod의 별도 Django 프로세스에서 실행합니다. 브라우저 문서 등록은 후속 실험입니다.
4. bash k8s/pg/run.sh open 으로 8050 포워딩을 다시 엽니다. 기존 계정으로 업무 매뉴얼 AI 검색을 확인합니다.
5. bash k8s/bridge/run.sh logs 로 신규 워커 로그를 확인합니다. bash k8s/bridge/run.sh web-reset 은 웹의 추가 환경 변수 2개만 제거합니다. 신규 서비스와 워커는 남습니다.

bond-worker는 bond36_probe 전용이고 bond-pg-worker는 기본 celery 큐로 실제 등록 서류 작업과 점검 작업을 받습니다. Redis는 실습용이며 영속화와 인증이 없습니다. 실제 개인정보를 입력하지 마세요. 기존 pipeline 명령은 Compose 측 DB 이력과 공유 FastAPI 지표를 표시합니다. Kubernetes의 작업 이력과 구분하세요.

</details>

<details>
<summary>STEP 36-5 · PostgreSQL 실습</summary>

<a id="step36-5"></a>

## STEP 36-5 · PostgreSQL 실습

프로젝트 루트에서 bash k8s/pg/run.sh 뒤에 아래 명령을 하나씩 붙여 실행합니다.

- deploy — kind-bond-dev / bond에 별도 DB와 웹을 배포합니다. 기본 StorageClass와 36-3 이미지가 필요합니다. 첫 배포 시 관리자 및 앱 암호를 임의 생성하여 Kubernetes Secret에 보관합니다. 기존 Compose와 SQLite 데이터는 가져오지 않습니다. 재실행 시 가상 고객을 10명까지 보충하고 점검 표식을 갱신합니다.
- verify — 실습 DB에 새 표식을 기록한 뒤 bond-pg36만 교체합니다. 실습 DB 접속이 잠시 중단됩니다. 새 Pod UID와 기존 볼륨, 표식, 건수를 확인합니다. 실행 중에는 실습 DB를 수정하지 마세요.
- status — Pod와 PVC 및 서비스 확인
- account — 실습용 관리자 demo36pg 최초 생성
- open — http://127.0.0.1:8050/ 접속, Ctrl+C로 포워딩 종료

로컬 개발 서버 전용입니다. 가상 데이터만 사용하세요. 기존 웹 8040과 쿠키가 겹칠 수 있어 별도의 비공개 브라우저 창을 권장합니다. PostgreSQL용 웹과 실제 문서 처리 워커의 연결은 후속 단계입니다. PVC는 백업이 아닙니다. kind 클러스터, 네임스페이스, PVC 및 Secret을 삭제하지 마세요.

</details>

<details>
<summary>STEP 36-4 · Kubernetes에서 가상 작업 확인</summary>

<a id="step36-4"></a>

## STEP 36-4 · Kubernetes에서 가상 작업 확인

STEP 36-3을 배포한 단일 노드 kind-bond-dev의 bond 네임스페이스에서만 실행합니다. 프로젝트 루트에서 아래 명령을 사용합니다.

- bash k8s/queue/run.sh deploy — 기존 웹 이미지와 Secret을 사용해 실습용 Redis와 워커를 배포하고 왕복 작업을 검사합니다.
- bash k8s/queue/run.sh check — 새 작업 ID로 21 × 2 계산을 재검사합니다.
- bash k8s/queue/run.sh logs — 워커 로그를 확인합니다.
- bash bond-k8s.sh status — 전체 상태를 확인합니다.

웹 Pod에서 실행한 점검 프로세스에만 BOND_REDIS 주소를 전달합니다. 웹 서버와 기존 Compose 설정은 유지합니다. 실습용 워커는 bond36_probe 큐만 소비합니다. 기존 프로젝트가 Celery 결과 저장을 끄므로 별도 Redis 키로 결과를 받아 비교합니다. 읽은 결과는 즉시 제거하고 읽지 않은 결과는 60초 후 만료합니다.

로컬 실습용 비영속 Redis이며 인증 없이 클러스터 내부에서 사용합니다. 외부 공개 및 실제 문서 전송을 하지 마세요. 웹 Pod의 SQLite는 공유되지 않습니다. 실제 문서 처리는 공용 DB와 AI 서비스가 연결된 이후에 진행합니다.

</details>

<details>
<summary>STEP 36-3 · Django 로컬 배포</summary>

<a id="step36-3"></a>

## STEP 36-3 · Django 로컬 배포

WSL에서 Docker Desktop을 시작하고 프로젝트 루트에서 실행합니다. 기존 kind-bond-dev의 bond 네임스페이스와 Compose 웹 이미지가 필요합니다.

- bash bond-k8s.sh start — Compose를 기동하고 기존 kind 노드를 점검합니다. 노드가 exited 상태이면 시작을 시도합니다. 클러스터를 재생성하지 않습니다.
- bash bond-k8s.sh deploy — Git HEAD의 Django 코드와 매뉴얼만 빌드합니다. 커밋하지 않은 소스는 포함되지 않습니다. 최초 실행 때 전용 Django 키를 Kubernetes Secret에 생성합니다.
- bash bond-k8s.sh account — 임시 실습 관리자 demo36의 비밀번호를 대화식으로 지정합니다.
- bash bond-k8s.sh open — 터미널을 유지하고 http://127.0.0.1:8040/ 에 접속합니다. Ctrl+C로 포워딩을 종료합니다.
- bash bond-k8s.sh status 또는 bash bond-k8s.sh logs — 상태와 Django 로그를 확인합니다.

개발 서버와 DEBUG를 사용하는 로컬 실습용입니다. 외부 공개 및 실제 고객 정보 입력을 금합니다. SQLite는 컨테이너 교체 시 초기화됩니다. 가상 고객 10명을 생성하며 새 DB에는 계정을 다시 만들어야 합니다. Compose PostgreSQL, Redis, AI는 연결하지 않습니다. 이번 실습은 로그인과 목록 확인까지만 진행합니다.

</details>

<details>
<summary>STEP 35-3 · Discord 알림 지연 단축</summary>

<a id="step35-3"></a>

## STEP 35-3 · Discord 알림 지연 단축

STEP 35-1과 동일한 Grafana Bond Operations 35 폴더의 bond-health 전용 그룹에 적용합니다. 기존 웹훅과 전역 정책은 그대로 둡니다. 재시작이 필요하지 않습니다.

    bash bond-docker.sh alerts-timing
    bash bond-docker.sh alerts-fast
    sleep 30
    bash bond-docker.sh alerts-check

alerts-timing은 저장된 설정을 조회합니다. 기본값 표시는 규칙별로 별도 지정한 값이 없다는 뜻입니다. alerts-fast는 5개 규칙이 모두 inactive ok일 때만 그룹 단위로 갱신합니다. 설정 중에는 Grafana에서 동시에 편집하지 마세요. 최초 백업은 ~/.config/bond-step29/before-fast-35.json 에 시간 설정만 저장합니다.

- 평가 간격 10초로 변경. 기존 60초였다면 이 그룹의 쿼리 실행 빈도는 6배입니다.
- 워커만 조건 유지 20초로 변경. 75초 응답 만료와 30초 주기 워커 점검은 유지합니다.
- 5개 규칙 최초 발송 대기 10초, 그룹 변경 확인 간격 30초. 같은 장애의 반복 통보 주기는 유지합니다.
- 10초 내 해소된 발송 대기 알림은 생략될 수 있습니다. 일시적 응답 지연이 알림으로 이어질 가능성이 이전보다 높아집니다.
- 규칙이 저장됐다는 메시지는 실제 Discord 도착 시간 측정과 구분하세요. 이전 수동 워커 복구 실험은 진행 중인 업무가 없을 때만 하세요.

원상 복구는 bash bond-docker.sh alerts-restore 로 합니다. 기존 백업의 시간 값을 복원하며 다른 규칙 속성과 수신처는 현재 설정을 유지합니다. 5개 규칙의 UID 및 조건과 수신처가 맞지 않으면 작업을 보류합니다. Grafana 볼륨 초기화 또는 규칙을 다시 만든 경우에는 적용값을 다시 점검하세요.

</details>

<details>
<summary>STEP 35-1 · Discord 장애 알림</summary>

<a id="step35-1"></a>

## STEP 35-1 · Discord 장애 알림

기존 Grafana와 Prometheus를 사용합니다. 서버 관리 권한이 있는 비공개 Discord 채널을 이용하세요. 이 단계는 새 컨테이너를 만들지 않습니다.

### 연락처 만들기

1. Discord 서버 설정에서 연동 또는 Integrations → Webhooks → 새 웹후크를 선택합니다. 채널을 확인하고 저장한 뒤 URL을 복사합니다.
2. http://127.0.0.1:3000/alerting/notifications 에서 Grafana Alertmanager를 선택하고 Contact points → Add contact point 로 이동합니다.
3. 이름을 Bond-Discord 로 지정하고 Discord 연동 한 개만 추가합니다. Webhook URL에 붙여 넣고 복구 알림 비활성화 옵션은 끈 상태로 둡니다.
4. 선택 사항인 Message에는 아래 템플릿을 사용합니다. 등록 규칙에는 업무 문서 원문과 고객별 식별자를 넣지 않습니다.

       {{ if eq .Status "firing" }}[점검 필요]{{ else }}[복구]{{ end }} 채권관리
       {{ range .Alerts }}{{ .Labels.alertname }} · {{ .Annotations.summary }}
       {{ end }}

5. Test → Send test notification 을 눌러 대상 채널에서 확인한 뒤 Save contact point 를 누르세요. 주소와 비밀번호를 소스, 채팅, 스크린샷에 넣지 마세요. 노출 시 웹훅을 교체하세요.

### 등록과 검사

    bash bond-docker.sh grafana-check
    bash bond-docker.sh alerts-init
    sleep 90
    bash bond-docker.sh alerts-check

alerts-init 은 관리자 인증으로 로컬 Grafana API에 전용 폴더와 누락된 규칙을 추가합니다. 기존 정책은 변경하지 않습니다. 등록 직후부터 조건에 따라 외부 채널에 알림이 전달될 수 있습니다. 웹훅은 Grafana가 데이터 볼륨에 관리합니다. 일반 stop과 start 후에도 유지됩니다. alerts-check 는 읽기 전용입니다.

### 기준

- 수집 대상 이상 — 네 대상 중 하나 이상이 2분간 UP이 아닌 경우
- Redis 조회 실패 — 조회 실패가 1분간 유지
- 워커 응답 지연 — 최근 75초 응답 표시가 사라진 상태가 1분간 유지
- 문서 처리 지연 — 장시간 대기 또는 만료 의심이 1분간 유지
- 문서 분석 반복 실패 — 최근 5분간 FAILED 2건 이상. REVIEW 제외

평가 주기와 알림 묶음 대기시간만큼 실제 도착이 늦을 수 있습니다. 대상 수집 자체가 중단되면 하위 지표의 데이터 없음은 정상으로 처리해 중복을 줄입니다. 쿼리 오류는 Grafana의 별도 오류 상태가 됩니다. 지표 하나만 사라지는 경우에는 alerts-check 로 점검하세요. PC, 네트워크 또는 Grafana 전체 중단은 외부 감시가 필요합니다.

규칙 평가 OK는 쿼리가 성공했다는 의미입니다. inactive는 정상 대기, pending은 지속 시간 확인 중, firing은 발생 상태입니다. 테스트 전송은 연락처 경로만 확인합니다. 장애 발생과 복구 알림은 별도 검증해야 합니다. 점검 시 Alert rules → Bond Operations 35 에서 해당 규칙을 일시 중지할 수 있습니다. 규칙을 삭제해도 업무 이력은 유지됩니다.

</details>

<details>
<summary>STEP 34-5 · GPU에서 한 건씩 처리할 때와 두 건씩 처리할 때 비교</summary>

<a id="step34-5"></a>

## STEP 34-5 · GPU에서 한 건씩 처리할 때와 두 건씩 처리할 때 비교

실험 명령은 운영 분석 경로를 바꾸지 않습니다. Docker Desktop을 켜 둔 상태에서 저장과 분석이 모두 끝난 뒤 점검 시간에 실행합니다. 중단할 수 없는 업무가 있다면 실험을 미루세요.

    bash bond-docker.sh stop
    bash bond-docker.sh batch-test
    bash bond-docker.sh start

stop 성공 후에만 실험합니다. 실험 실패 시에도 start로 다시 켭니다. 기존 종료 동작에 따라 Redis 임시 상태와 모델 로딩 상태가 초기화됩니다. 기존 DB와 파일, Docker 볼륨은 유지합니다. 실험은 기존 GPU 이미지와 로컬 모델 캐시를 사용하는 일회용 컨테이너에서 실행합니다. GPU를 공유하는 다른 프로그램과 프로젝트의 중복 실행은 피하세요.

가상 문서 네 건을 미리 준비하고 같은 모델로 한 건씩 4번 또는 두 건씩 2번 generate를 호출합니다. 예열 4건을 제외하고 순서와 문서 배치를 뒤집어 총 16건의 JSON 값과 순서를 검사합니다. B와 D의 배정액은 null이어야 합니다. 잘못된 결과가 하나라도 있으면 속도 요약을 내지 않습니다.

두 건씩 묶는 실험은 서로 다른 입력 행과 왼쪽 패딩을 사용합니다. 과거 STEP 34-4의 웹 요청 시간과 직접 비교하지 마세요. 이번 실행 내에서만 두 방식의 첫 결과, 중앙값, 네 건 전체 완료 시간과 PyTorch 최대 할당량을 비교하세요. 음수 변화율은 시간 단축입니다. 측정에는 입력 준비와 결과 검증이 포함됩니다. 요청을 모으는 시간, OCR, 네트워크, DB, Redis, 웹 화면 대기 및 GPU 전체 사용량은 측정하지 않습니다. Grafana에는 기록되지 않습니다.

최종 적용 전에는 다양한 문서 유형과 길이, 실제 요청 간격에서의 지연과 결과 분리, 메모리 부족 시 복구 검증이 추가로 필요합니다.

</details>

<details>
<summary>STEP 34-4 · 동시 요청 2건과 4건</summary>

<a id="step34-4"></a>

## STEP 34-4 · 동시 요청 2건과 4건

STEP 34-3을 적용한 폴더에서 실행합니다. 기존 benchmark는 그대로 유지합니다.

1. bash bond-docker.sh health 로 서비스를 점검합니다.
2. 다른 분석을 끝낸 뒤 bash bond-docker.sh load-test 를 실행합니다.
3. 동시 2건 요약과 동시 4건 요약, 정답 대조 결과를 확인합니다.

예열 2건을 제외하고 두 방식에 같은 가상 문서를 절반씩 섞어 보냅니다. 첫 회는 직접 호출 후 비동기, 두 번째는 역순입니다. 2건과 4건에서 각각 두 회씩 총 24건입니다. 동시 출발 후 개별 결과를 받을 때까지의 중앙값과 최장 시간, 각 회 마지막 응답 시간의 평균을 기록합니다. 접수는 Redis 큐 등록 호출이 반환된 시점입니다. 불일치나 오류가 있으면 현재 묶음을 정리하고 다음 측정을 중단합니다.

기존 FastAPI와 Qwen을 공유합니다. 실험 중 별도 AI 요청과 서비스 종료를 피하세요. AI 로그 및 M05에 포함됩니다. 업무 이력은 생성하지 않습니다. 실험 전용 워커는 web에서 임시로 동작하며 Redis 13번과 14번을 사용합니다. 업무용 워커와 브라우저, OCR, 권한 검사, DB 저장은 측정에 포함되지 않습니다. 업무용 M09, M12로 실험 처리량을 판단하지 마세요.

정답 일치 여부를 먼저 보고 두 방식의 지연을 비교합니다. 가상 문서 두 종류의 소규모 결과만으로 운영 처리 용량이나 전체 문서의 정확도를 확정하지 않습니다.

</details>

<details>
<summary>STEP 34-3 · 가상 문서 단건 비교</summary>

<a id="step34-3"></a>

## STEP 34-3 · 가상 문서 단건 비교

STEP 34-1 설치 이후 서비스를 켜고 기존 분석을 끝낸 뒤 실행합니다. 다른 사용자 요청이나 모델 재시작은 측정에 영향을 줍니다. 실험 중 stop과 restart는 사용하지 마세요.

1. bash bond-docker.sh grafana-refresh 로 Grafana만 다시 생성합니다. 대시보드의 M10 제목, M02 실패 누계와 M11 색상을 갱신합니다.
2. bash bond-docker.sh benchmark 로 2회 예열 후 8회 측정합니다.
3. 각 모드별 결과 수신 중앙값과 범위, 비동기 큐 접수 중앙값을 구분합니다. 중앙값 차이가 양수라면 비동기 결과를 받기까지 더 오래 걸렸다는 뜻입니다.

web 안에서 별도 프로세스가 동일한 FastAPI /document/compare 를 호출합니다. 직접 호출과 임시 단일 Celery 워커(solo, Redis 13번 큐와 14번 결과 저장소)를 교차 실행합니다. A는 전 항목이 명시된 문서이며 B는 당사 배정액이 빠진 문서입니다. 규칙, 금액 검산, AI 5개 항목과 검토 목록이 기대치와 다르면 중단합니다. 표시되는 MATCH와 CHECK_ORIGINAL은 이 실험의 예상 대조 결과입니다.

업무 이력에 실험 작업을 쓰지 않습니다. AI 서버가 실제로 추론하므로 M05와 AI 로그에는 포함됩니다. 분석 중지 여부는 업무용 워커와 분리되어 있어 M09에 실험 건수가 표시되지 않습니다. OCR, 원본 업로드, 브라우저 폴링, 권한 처리, DB 기록, 동시 부하를 제외한 단건 비교입니다. 실제 서비스의 처리 방식을 변경하지 않습니다.

</details>

<details>
<summary>STEP 34-1 · 채권관리 AI 문서 분석 대시보드</summary>

<a id="step34-1"></a>

## STEP 34-1 · 채권관리 AI 문서 분석 대시보드

STEP 33-5 적용 후 WSL의 프로젝트 폴더에서 실행합니다. PostgreSQL, GPU와 단일 워커를 사용합니다.

1. bash bond-docker.sh grafana 로 전체 서비스를 시작합니다. 첫 실행에는 Grafana 이미지 다운로드가 필요합니다.
2. http://127.0.0.1:3000/d/bond-ai/overview 에서 admin으로 로그인합니다. WSL에서 cut -d= -f2- ~/.config/bond-step29/grafana.env 로 초기 암호를 확인합니다. 화면 공유 또는 로그 전달 시 암호를 가리세요.
3. bash bond-docker.sh grafana-check 로 대시보드 등록 및 Grafana를 통한 수집 대상 4개의 응답을 확인합니다. bash bond-docker.sh pipeline 과 패널 수치를 비교하세요.
4. 이후 start, health, stop, restart에 Grafana가 포함됩니다. Grafana만 다시 검사할 때는 grafana-check 를 사용하세요.

로컬 3000 포트는 Grafana 전용입니다. 관리자 암호는 최초 생성 후 보관하세요. Grafana에서 변경한 경우 위 파일의 GF_SECURITY_ADMIN_PASSWORD 값도 일치시켜야 자동 인증 검사가 동작합니다. 파일을 삭제하거나 공유하지 마세요. 기존 Grafana 데이터 볼륨에는 초기 암호 설정이 재적용되지 않습니다.

상단 수치는 현재 값입니다. 하단 그래프는 기본 최근 1시간이며 10초마다 갱신합니다. M01, M02, M04, M06은 DB 누계 기준입니다. M05는 AI 프로세스 시작 이후 성공한 추론의 평균으로 모델 로딩을 제외합니다. 최근 5분 종료 건수에는 REVIEW도 포함하며 실패율의 분자에는 FAILED만 들어갑니다. 측정 전과 수집 오류는 따로 표시됩니다. 대시보드 원본은 docker/grafana/overview.json 에 있습니다.

이전 웹 종료 동작은 유지합니다. stop 이후 docker inspect -f '{{.State.ExitCode}} {{.State.OOMKilled}}' bond_step29-web-1 로 직전 종료 상태를 확인할 수 있습니다.

</details>

<details>
<summary>STEP 33-5 · WSL에서 서비스 관리</summary>

<a id="step33-5"></a>

## STEP 33-5 · WSL에서 서비스 관리

STEP 33-4 적용 후 PostgreSQL, GPU, 단일 워커 구성에서 사용합니다. Docker Desktop이 실행 중이고 기존 이미지와 환경 파일이 필요합니다. 이 명령들은 새 이미지 빌드, DB 마이그레이션, 볼륨 삭제를 수행하지 않습니다.

프로젝트 최상위에서 bash bond-docker.sh 뒤에 다음 명령 중 하나를 붙입니다.

- start — db, redis, ai, prometheus 준비 후 web, worker를 시작하고 health를 실행합니다. 기존 컨테이너를 재사용합니다.
- health — 컨테이너 6개, PostgreSQL 실제 쿼리, 단일 Celery 워커와 Redis 응답, Prometheus 대상 4개를 검사합니다. Qwen 추론 테스트는 qwen으로 별도 실행합니다.
- pipeline — M01~M12 지표를 확인합니다. 재시작 직후에는 다음 수집까지 약 15초 기다려 주세요.
- stop — 웹 중단 전후에 DB의 미종료 분석 및 Redis 기본 대기열을 검사합니다. 워커를 먼저 종료한 다음 기반 서비스를 종료합니다.
- restart — stop 성공 후 start를 수행합니다. AI 프로세스의 모델 캐시와 Redis의 임시 데이터가 초기화됩니다.
- monitor-worker — STEP 33-4 방식으로 웹과 워커를 재생성할 때 사용합니다. 기반 서비스부터 준비합니다.

### 주의사항

stop, restart, monitor-worker 전에는 저장, 파일 업로드, 동기 AI 요청을 마치고 신규 사용을 잠시 멈추세요. 자동 검사는 비동기 문서 분석만 대상으로 합니다. 실행 중인 worker가 없거나 조회 실패 시 종료를 보류합니다. 꺼진 서비스는 start로 먼저 복구하세요. 이전 장애로 QUEUED, RUNNING 기록이 남아 있으면 history와 jobs로 확인하세요. 자동으로 삭제하지 않습니다.

실패 시 bash bond-docker.sh health 및 bash bond-docker.sh logs로 확인하세요. DB 초기화나 볼륨 삭제는 필요하지 않습니다.

</details>

<details>
<summary>STEP 33-4 · Redis와 단일 Celery Worker 상태</summary>

<a id="step33-4"></a>

## STEP 33-4 · Redis와 단일 Celery Worker 상태

STEP 33-3 적용 후 PostgreSQL 환경에서 사용합니다. 미완료 작업을 끝내고 신규 요청을 잠시 멈춘 뒤 실행하세요. monitor-worker는 web과 worker만 다시 만듭니다. AI, DB, Redis, Prometheus는 재시작하지 않습니다.

```bash
python3 bond_step33_4.zip --check
python3 bond_step33_4.zip
bash bond-docker.sh monitor-worker
sleep 15
bash bond-docker.sh pipeline
bash bond-docker.sh test
```

### Prometheus Query에 입력할 항목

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

</details>

<details>
<summary>STEP 33-3 · 원본 재분석 지표</summary>

<a id="step33-3"></a>

## STEP 33-3 · 원본 재분석 지표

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

### Prometheus 웹 화면에서 실행할 PromQL

최근 5분의 평균 대기시간, 문서 추론시간, 전체시간을 밀리초로 조회합니다. 해당 구간에 측정 건이 없으면 값이 없을 수 있습니다. 각 줄을 따로 실행하세요.

```promql
1000 * rate(bond_scan_wait_seconds_sum[5m]) / (rate(bond_scan_wait_seconds_count[5m]) > 0)
1000 * rate(bond_qwen_inference_seconds_sum{kind="document"}[5m]) / (rate(bond_qwen_inference_seconds_count{kind="document"}[5m]) > 0)
1000 * rate(bond_scan_total_seconds_sum[5m]) / (rate(bond_scan_total_seconds_count[5m]) > 0)
```

기존 가상 단일 문서의 원본 백그라운드 분석을 한 번 실행합니다. 종료 후 15초 뒤 history와 pipeline을 비교하세요. history는 개별 작업이고 pipeline은 집계입니다. 지표에는 작업 ID, 원문이나 고객 식별자를 넣지 않습니다. 매뉴얼 테스트는 bash bond-docker.sh qwen 명령으로 별도 확인합니다.

</details>

<details>
<summary>STEP 33-2 · Django와 FastAPI 지표 연결</summary>

<a id="step33-2"></a>

## STEP 33-2 · Django와 FastAPI 지표 연결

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

</details>

<details>
<summary>STEP 33-1 · Prometheus 연결</summary>

<a id="step33-1"></a>

## STEP 33-1 · Prometheus 연결

기준은 main 583639b입니다. 이 문서의 업무별 수정 안내에 있는 STEP 33 복원 안내는 채권 목록 수정용입니다. 이 작업에는 적용하지 마세요.

PostgreSQL 모드에서 프로젝트 루트의 `bash bond-docker.sh monitor`로 Prometheus만 시작합니다. 기존 Django, FastAPI, Redis, DB, Worker는 다시 만들지 않습니다. 이 단계에서는 앱 지표를 추가하지 않습니다.

- `bash bond-docker.sh monitor-check`로 수집 확인
- `bash bond-docker.sh monitor-logs`로 시작 오류 확인
- `bash bond-docker.sh monitor-stop`으로 수집 중지
- http://127.0.0.1:9090/targets 에서 prometheus UP 확인
- 쿼리 화면에서 `up{job="prometheus"}` 값 1 확인

프로젝트의 Compose 파일은 compose.bond.yaml 하나입니다. docker/prometheus.yml은 수집 설정입니다. 10초마다 자체 지표를 수집하며 전용 볼륨 bond_prometheus의 보존 기준은 7일 또는 1GB 중 먼저 도달하는 쪽입니다. 실제 볼륨 크기는 1GB를 넘을 수 있습니다.

PostgreSQL 환경에서 cpu 또는 gpu 명령으로 전체 구성을 시작하면 Prometheus도 시작합니다. SQLite 구성은 유지됩니다. DB 초기화와 마이그레이션은 필요 없습니다.

</details>

<details>
<summary>STEP 32-3 원본 재분석 이력</summary>

<a id="step32-3"></a>

## STEP 32-3 원본 재분석 이력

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

</details>

<details>
<summary>STEP 32-1 · 등록 원본 백그라운드 분석</summary>

<a id="step32"></a>

## STEP 32-1 · 등록 원본 백그라운드 분석

STEP 31 PostgreSQL 이전을 마친 WSL 개발 환경에서 사용합니다. pg-init을 다시 실행하지 마세요. 별도 마이그레이션은 없습니다. 프로젝트 루트에서 아래 명령을 순서대로 실행하고 오류가 나면 해당 단계에서 멈추세요.

```bash
bash bond-docker.sh backup
python3 bond_step32.zip
bash bond-docker.sh gpu
bash bond-docker.sh ps
bash bond-docker.sh queue-check
bash bond-docker.sh test
```

### 기능 확인

1. 기존 계정으로 로그인해 담당 채권의 채무재조정에서 등록된 가상 서류를 엽니다.
2. 원본 백그라운드 분석을 클릭하고 다른 채권을 조회해 보세요. 열려 있는 입력란의 수정 사항은 먼저 저장하세요.
3. 같은 서류로 돌아오면 작업 상태를 자동 조회합니다. 완료 시 일치한 항목 수 또는 원본 확인이 필요한 항목명이 표시됩니다. 기존 승인값과 서류는 그대로 유지됩니다.
4. bash bond-docker.sh jobs 또는 watch로 같은 job_id의 job_enqueued, worker_start, predict_done, worker_end를 확인합니다. 등록 시 HTTP 202는 접수를 의미합니다. 실제 처리 결과는 worker_end에서 확인합니다.

### 처리 범위

신규 버튼은 이미 등록된 원본을 대상으로 합니다. 새 파일 등록과 교체, 기존 실시간 비교, 수동 승인 흐름은 유지됩니다. 이 기능은 입력창에서 편집한 텍스트를 읽지 않습니다. 원문이 4,000자를 넘거나 공란, 복수 문서, 불일치 등이 있으면 기존 비교 화면에서 원하는 부분을 선택해 확인합니다.

Django의 background_scan은 POST에서 BackgroundScanSerializer로 입력을 검사하고 GET에서 현재 상태를 조회합니다. 요청자와 채권 및 파일 권한을 확인합니다. Redis에는 대기열과 상태가 있고 작업 메시지는 내부 번호만 전달합니다. Celery 워커가 PostgreSQL에서 권한과 원본을 확인하고 FastAPI의 /document/extract 및 /document/compare로 보냅니다. 처리 후에도 권한을 확인합니다. 자동 승인하거나 새 원본을 저장하지 않습니다.

같은 사용자와 서류의 진행 중 작업은 중복으로 등록되지 않습니다. 대기 또는 실행 상태는 각 단계에서 최대 10분, 최종 상태는 15분간 임시 보관합니다. 원문과 추출값은 결과에 보관하지 않습니다. Redis는 디스크에 저장하지 않으므로 재시작할 때 대기 작업과 결과가 사라질 수 있습니다. 이상이 있으면 queue-check와 logs 명령으로 확인하고 다시 분석하세요. DB 볼륨은 삭제하지 마세요.

</details>

<details>
<summary>STEP 31 · 로컬 실습 DB 이전</summary>

<a id="step31"></a>

## STEP 31 · 로컬 실습 DB 이전

STEP 30-6의 fac6bee와 Docker Desktop WSL 환경을 기준으로 합니다. 전환 전후에 동일한 가상 고객을 확인하세요. 실습 중 다른 사용자의 접속과 로컬 Django, 예약 작업 등 DB 쓰기를 중지합니다.

### 최초 한 번

1. 기존 서버에서 bash bond-docker.sh backup 으로 SQLite 백업을 만들고 bash bond-docker.sh down 으로 종료합니다.
2. 프로젝트 루트에서 python3 bond_step31.zip 을 실행합니다. 원본 코드는 ~/bond_backups 아래 별도 폴더에 보관됩니다.
3. bash bond-docker.sh pg-init 으로 빈 PostgreSQL에 데이터를 옮깁니다. 스냅샷을 읽기 전용으로 열고 모든 대상 행과 필드를 대조합니다. 로그인 세션은 옮기지 않으며 마이그레이션 이력은 새 DB에서 생성합니다.
4. 완료 문구와 PostgreSQL 백업 경로가 출력되면 bash bond-docker.sh gpu 로 시작합니다. GPU 없이 사용하려면 cpu 로 시작하세요.
5. bash bond-docker.sh db-info 에서 postgresql과 테이블별 건수를 확인한 뒤 bash bond-docker.sh test 를 실행합니다. 브라우저에서 로그인하고 상담, 약속, 서류 열람과 AI 추천을 점검합니다.

### 이후 운영

- 기존 gpu, cpu, ps, watch, jobs, logs, test, down 명령을 유지합니다. pg-init은 반복하지 않습니다.
- bash bond-docker.sh backup 은 전환 후 실행 중인 db 컨테이너에서 PostgreSQL 덤프를 생성합니다. 기존 SQLite는 전환 시점 상태로 유지되며 새 데이터가 동기화되지 않습니다.
- PG 데이터는 Compose의 bond_pg16 볼륨에 있습니다. db는 호스트 포트를 열지 않습니다. 볼륨 삭제 명령과 Docker Desktop의 볼륨 정리는 피하세요.
- 비밀번호 파일 .env.bond-pg-pending 은 복사 검증 성공 시 .env.bond-postgres 로 바뀝니다. 삭제, 공유, Git 등록을 피하고 .env.local 과 함께 안전하게 별도 보관하세요. 백업 파일에도 고객 자료가 들어 있습니다.
- 전환 후 호스트에서 manage.py로 예전 SQLite에 쓰는 실수를 막았습니다. Docker 실행 스크립트를 사용하세요.
- 기존에 접속한 PostgreSQL이 비어 있지 않다면 복사를 거부합니다. 오류 시 마지막 오류 문구와 실패한 단계만 확인하세요. 비밀번호, 원문, DB 파일은 공유하지 마세요.
- 검증 실패 후 .env.bond-postgres 가 생성되지 않았다면 기존 gpu 명령은 SQLite를 사용합니다. 새 DB에 이미 자료가 있으면 임의로 지우거나 재시도하지 마세요. 성공 후 백업 단계에서만 실패한 경우 db를 유지하고 backup 을 재실행합니다.
- 이전 직후 되돌려야 할 때는 신규 입력을 멈추고 PostgreSQL을 먼저 백업합니다. 전환 후 입력이 있다면 두 DB의 차이를 확인하고 반영하기 전까지 전환 설정을 바꾸지 마세요. 전환 이후 입력이 없을 때만 down 후 .env.bond-postgres 를 안전한 별도 위치로 옮기고 gpu 로 기존 SQLite를 시작할 수 있습니다. 해당 파일을 보관해야 원래 PostgreSQL로 재접속할 수 있습니다.

</details>

<details>
<summary>STEP 29 · WSL 로컬 실습용 Docker</summary>

<a id="step29"></a>

## STEP 29 · WSL 로컬 실습용 Docker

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

### DB 점검이 실패하는 경우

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

</details>
