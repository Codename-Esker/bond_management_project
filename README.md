# 채권 관리 시스템

관리자는 전체 채권에서 정·부담당자를 지정하고 당일 정상화 건수와 직원별 회수액을 확인합니다. 근무자는 배정된 채권을 검색해 문서 출력과 채무재조정 서류 관리를 진행합니다. 가상계좌와 신용보고서에는 모의 데이터를 사용합니다.

[업무별 수정 위치와 STEP 33 복원 방법](docs/maintenance.md)

## 업무 흐름과 설계

[STEP 12 프로젝트 소개와 흐름도 6종](docs/step12/README.md) · [입금 처리](docs/step12/02_payment_pipeline.svg) · [담당자별 업무](docs/step12/bond_workflow_diagram.svg)

## WSL에서 처음 실행하기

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

### 로컬 설정 만들기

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

### 빈 실습 DB 준비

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

### 서버 실행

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

## 판단 기준

- 평일 약정은 다음 날부터, 휴일 약정은 다음 영업일부터 달력 일수로 계산합니다. 오늘 대조 자료가 없는 잔액 보유 채권은 입금 확인 대기입니다.
- 연체 7일부터 독촉장, 15일부터 내용증명, 21일부터 기한이익상실 통지서를 검토합니다. 상세 상태와 출력 문서는 같은 함수로 결정합니다. 별도 법조치 검토 표시는 60영업일부터 추가됩니다.
- 정상화는 채권별로 집계합니다. 회수액은 입금 자료 최초 반영 당시 정담당자에게 귀속합니다.
- 개인회생 인식 결과는 원본과 대조해야 합니다. 법원 진행 내용은 외부 사이트 조회 후 캡처해 보관합니다.

## 배포 전 확인

배포 환경에는 별도로 생성한 DJANGO_SECRET_KEY, DJANGO_DEBUG=0, 쉼표로 구분한 DJANGO_ALLOWED_HOSTS를 설정합니다. HTTPS와 보안 쿠키를 사용합니다. TLS 종료 지점과 정적 파일 제공 방식을 확인하고 `python manage.py collectstatic`, `python manage.py check --deploy`를 실행합니다. 하위 도메인의 HTTPS 적용 범위와 HSTS 사전 등록 여부는 도메인 운영자가 결정합니다. 기본 배포 설정에서 W005와 W021 경고가 표시됩니다.

## 채권 상세와 회수관리 (STEP 07-1)

기존 DB를 백업한 뒤 backend에서 `python manage.py migrate`를 실행합니다. 0011은 상담, 담보, 시세 및 담보채권 테이블을 추가합니다. 실습에는 가상 자료만 사용하세요.

- 채권 목록의 이전·다음은 현재 정렬 순서를 따릅니다.
- 상담은 발신 업무를 기준으로 저장합니다. 등록 시점의 서버 시각, 로그인 사용자, 업무번호와 고객 휴대폰번호를 기록합니다. 실제 통화 내역을 수신하지 않습니다.
- 프로젝트 최상위 .env.local에 `export BOND_OFFICE_PHONE='업무번호'`를 넣습니다. 직원별 번호가 있으면 사용자 PK가 3인 경우 `BOND_PHONE_3`이 공용 번호보다 우선합니다. 값을 바꾼 뒤 환경 파일을 다시 적용하고 서버를 재시작하세요.
- 근무자 금일 입금률은 한국 날짜 기준으로 오늘 확인한 정·부담당 채권 중 오늘 입금이 있는 채권의 원대출금 합계를 사용합니다. 담당자가 바뀌면 현재 배정 기준으로 보입니다. 관리자 직원별 회수 실적은 기존 입금 당시 정담당자 기준입니다.
- 대출명에 자동차담보, 차량담보, 차담대가 있으면 차량정보를, 주택담보, 부동산담보, 주담대가 있으면 부동산정보를 표시합니다. 자산별 자료는 해당 채권에만 연결됩니다.
- 차량은 오늘 확인한 매물명과 호가를 출처별로 붙여넣습니다. 한 줄에 한 건씩 만원 단위로 입력합니다. 동일한 출처, 날짜, 설명과 금액은 한 번만 집계합니다. 원 단위 개별 입력도 가능합니다. 자동 수집, 신용기관 조회, 소유권 확인은 지원하지 않습니다.
- 아파트 매매 조회에는 [공공데이터포털](https://www.data.go.kr/data/15126469/openapi.do) 활용 신청 후 .env.local에 MOLIT_API_KEY 환경변수로 일반 인증키(Decoding)를 설정합니다. 지역코드와 계약월로 요청 후 법정동, 단지명, 전용면적 ±0.5㎡로 비교합니다. 거래 해제 표시를 제외합니다. 월별 조회 결과는 저장하지 않습니다. 등록한 KB시세 및 최근 90일 직접 등록한 실거래 비교와 분리합니다.

## 변제계획 검토 (STEP 10)

기존 DB를 백업하고 backend에서 `python manage.py migrate`로 0013을 적용합니다. 이전 스캔의 원본과 인식값은 보존되지만 자동 승인하지 않습니다. 실습에는 가상 자료만 사용하세요.

1. 정·부담당자가 채무재조정 → 개인회생에서 원본을 등록하고 원본 대조 및 검토를 엽니다.
2. 월 변제금, 변제기간, 횟수, 총액을 대조한 후 승인 요청을 누릅니다. 월 변제금과 횟수의 곱이 총액과 다르면 메모를 작성합니다.
3. 관리자는 전체 채권 조회 → 변제계획 승인 대기에서 요청을 승인하거나 사유와 함께 반려합니다. 관리자가 원본을 직접 대조해 승인할 수도 있습니다.
4. 승인값만 채권 목록·상세의 개인회생 항목에 표시합니다. 대출잔액·연체일수·입금자료는 변경하지 않습니다. 기존 승인본은 새 서류 등록 또는 반려 시 유지됩니다. 승인 취소는 적용값만 해제하며 이전 승인본을 자동 복원하지 않습니다.

문서 전체의 명시적 항목을 읽습니다. 채권자별 배분액을 식별하거나 단계별 변제표를 재구성하지 않으므로 반드시 원본과 대조하세요.

## 외부 자료와 전화 앱 연결 (STEP 11)

채권 상세의 ☎ 버튼은 휴대폰번호를 확인한 뒤 기본 전화 앱으로 전달합니다. tel 링크를 처리할 수 있는 앱이 필요합니다. 발신 회선은 앱에서 선택하세요. 화면에 표시되는 업무번호 설정은 발신 회선을 제어하지 않습니다. 통화 연결과 상담내용은 자동 저장되지 않습니다. 실습용 번호에는 발신하지 마세요.

관리자는 채권 상세에서 **입금자료 가져오기**를 열 수 있습니다. 은행 API 연결 없이 프로젝트용 JSON 파일을 반영합니다. 가상 데이터만 사용하세요. 파일 자체의 진위는 검증하지 않으므로 출처를 확인한 자료만 사용하세요.

1. 입금테스트 고객에서 예시 JSON을 내려받습니다. 기존 모의 미납액이 있으면 그 금액의 입금 한 건을 파일에 추가합니다. 다운로드만으로 DB는 바뀌지 않습니다.
2. 파일을 선택하고 미리보기를 눌러 신규 거래, 전체 약정과 적용 후 예상 상태를 확인합니다.
3. 체크 후 10분 안에 반영합니다. 연체 계산 및 회수 통계에 사용하며 대출잔액은 직접 변경하지 않습니다.

### 파일 형식 예시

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

## 당사 대출 상세와 모의 신용정보조회 (STEP 11-1)

기존 DB를 백업하고 backend에서 `python manage.py migrate`를 실행해 0014를 적용합니다.

- **채권 정보 → 자세히**에서 선택한 계약의 상환조건과 승인된 개인회생 정보, 고객의 최근 저장 점수, 약정별 충당액과 실제 입금 거래를 확인합니다. 동일 회원의 다른 계약은 로그인 사용자가 조회할 수 있는 계약만 표시합니다. 이 화면을 열어도 신용조회 이력은 생성되지 않습니다.
- **신용정보조회**는 고객 단위의 모의 보고서를 열고 열람자, 열람시각, 점수 자료 및 타기관 잔액·계약 수를 기록합니다. 직전 점수 기준일과 비교하며 이전 기준일의 보고서 열람 기록이 있으면 잔액·건수 증감도 표시합니다. 근무자는 본인의 열람 기록만, 관리자는 해당 고객의 전체 담당자 중 최근 10건을 볼 수 있습니다. 실제 NICE·KCB에 연결하지 않습니다.
- 기존 계약에 없는 계약번호, 금리, 총회차는 Django 관리자에서 입력할 수 있습니다. JSON 약정 행에 원 단위 정수 principal과 interest를 함께 제공하면 두 값의 합이 amount와 같은지 검사합니다. 구분 자료가 없으면 추정하지 않습니다. 기존 약정은 웹 가져오기에서 변경할 수 없습니다.
- 선택 사항으로 `python manage.py seed_report_demo --owner cha`를 실행하면 DEMO-REPORT 실습 고객과 계약 2건, 모의 점수 2회, 타기관 대출 3건, 모의 입금 16건을 생성합니다. 기존 회원을 수정하지 않으며 재실행해도 데모를 덮어쓰지 않습니다. 모의 입금도 기간별 통계에 포함됩니다. 자료 기준일이 지난 후에는 입금 확인 대기로 표시될 수 있습니다.
- 기존 2026년 실습 회원용 `python manage.py seed_credit_reports`는 1~10번 중 4번을 제외한 모의 보고서에 예시 점수 이력을 보충합니다. 실습용 DB에서만 실행하세요.
