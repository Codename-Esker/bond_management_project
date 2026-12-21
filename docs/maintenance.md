# 업무별 수정 안내

VS Code에서 Ctrl+P를 누르고 파일명을 입력한 뒤 Ctrl+F로 아래 함수나 문구를 찾습니다. Python 업무 파일은 대부분 `backend/customers/`에 있습니다.

| 바꾸고 싶은 내용 | 먼저 볼 파일 | 찾을 위치 |
|---|---|---|
| 채권 검색 항목과 표시 이름 | [portfolio.py](../backend/customers/portfolio.py) | SEARCH_FIELDS, OWNER_FIELDS |
| 검색 입력값과 선택 번호 검사 | [serializers.py](../backend/customers/serializers.py) | PortfolioSearchSerializer, OpenLoansSerializer |
| 누가 어떤 채권을 볼 수 있는지 | [access.py](../backend/customers/access.py) | assigned_loans |
| 배정 가능한 직원 | [access.py](../backend/customers/access.py) | employees |
| 정·부담당자 중복 금지 및 일괄 변경 | [portfolio.py](../backend/customers/portfolio.py) | update_owners |
| 표의 열과 선택 버튼 | [portfolio.html](../backend/templates/customers/portfolio.html) | 조회 목록, updateSelection |
| 연체일과 업무 단계 | [collections_rules.py](../backend/customers/collections_rules.py) | payment_status, overdue_status |
| 오늘 회수액과 정상화 건수 | [daily_recovery.py](../backend/customers/daily_recovery.py) | daily_recovery |
| 기간별 회수 통계 | [statistics.py](../backend/customers/statistics.py) | PeriodForm, summarize |
| AI 상태 확인 간격과 안내 문구 | [background.js](../backend/static/js/background.js) | pollInterval, labels |
| AI 작업 상태와 만료 시간 | [scan_jobs.py](../backend/customers/scan_jobs.py) | transition, RESULT_TTL |
| 원본 비교 결과와 검토 기준 | [tasks.py](../backend/customers/tasks.py) | compare_original |

예를 들어 검색창의 ‘대출명’을 ‘상품명’으로 바꾸려면 SEARCH_FIELDS의 한글 표시만 수정합니다. 표 머리글도 바꾸려면 portfolio.html의 대출명도 함께 수정합니다. 검색 키인 product는 유지합니다.

새 열을 추가할 때는 해당 화면의 Python 조회문에서 `.only(...)`에 필요한 필드가 들어 있는지 확인합니다. 누락하면 행마다 추가로 데이터베이스에 접근할 수 있습니다.

## 수정 후 확인

Docker 서비스가 실행 중인 프로젝트 최상위 폴더에서 `bash bond-docker.sh test`를 실행합니다. Django와 AI 양쪽에 OK가 표시되는지 확인합니다. [채권 목록 테스트](../backend/customers/test_portfolio.py)는 선택 순서, 권한, 부분 변경 방지와 조회 횟수를 검증합니다.

화면을 바꿨다면 가상 자료로 전체 선택 → 한 건 해제 → 채권관리 → 뒤로 가기 순서로 선택 건수를 확인합니다. AI 분석 중 다른 탭으로 이동하면 상태 조회만 쉬고 서버 작업은 계속됩니다. 결과는 완료 후 15분간 보관됩니다.

## STEP 33 변경 되돌리기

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
