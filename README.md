# 채권 관리 시스템

관리자는 전체 채권에서 정·부담당자를 지정하고 당일 정상화 건수와 직원별 회수액을 확인합니다. 근무자는 배정된 채권을 검색해 문서 출력과 채무재조정 서류 관리를 진행합니다. 가상계좌와 신용보고서에는 모의 데이터를 사용합니다.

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
