# STEP 17 · 채권관리 업무 지원

Django와 분리해 실행하는 로컬 FastAPI 실습 서버입니다. 현재 규칙 기반으로 동작하며 모델을 내려받거나 DB에 기록하지 않습니다. 인증이 없는 로컬 실습용이므로 가상 자료만 사용하고 외부에 공개하지 마세요.

## WSL 실행

프로젝트 루트에서 Python 3.12 기준으로 실행합니다. 기존 Django 서버는 별도 터미널에 둡니다.

```bash
cd ai_service
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m uvicorn app.main:app --host 127.0.0.1 --port 8020
```

[실습 화면](http://127.0.0.1:8020/) · [상태](http://127.0.0.1:8020/health) · [API](http://127.0.0.1:8020/docs)

## 검증 순서

1. 변제계획서 분석에서 예시를 실행합니다. 월 30만 원 × 36회와 총액이 일치합니다. 당사 배정액은 근거가 없어 확인이 필요합니다.
2. 36회를 35회로 바꾸면 불일치가 표시됩니다. 변제기간은 변제횟수로 추정하지 않습니다.
3. 업무 매뉴얼 검색에서 예시 질문을 실행하고 자료 제목을 확인합니다. 주차장 위치를 검색하면 결과가 없습니다.

## 구현 범위

- app/main.py에서 요청 형식과 API 경로를 관리합니다.
- app/document/service.py는 변제계획서 제목과 한 줄에 한 항목으로 적은 텍스트만 읽습니다. 금액은 양의 정수와 원 단위를 사용합니다. 총액 비교는 동일 금액을 매회 납입하는 예시에 한정합니다. 중복 항목은 비워 두며 모든 추출 결과는 검토 대상입니다.
- app/manual/service.py는 가상 교육자료 3건을 키워드로 검색해 본문을 그대로 반환합니다. 실무 규정이나 법률 안내로 사용하지 마세요.
- 모델, 실제 PDF·OCR 연동, 승인·저장, 벡터 검색은 후속 단계입니다. 모델과 내부 자료는 각각 models/와 data/에 두고 Git에서 제외합니다.

다음 단계에서 WSL 터미널의 `nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv` 결과를 바탕으로 모델 크기를 결정합니다.
