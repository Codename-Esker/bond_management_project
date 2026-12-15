# STEP 17–21 · 채권관리 업무 지원

Django와 분리해 실행하는 로컬 FastAPI 실습 서버입니다. 규칙 분석과 로컬 Qwen 비교 분석을 지원합니다. 웹 서버는 모델을 내려받거나 DB에 기록하지 않습니다. 인증이 없는 로컬 실습용이므로 가상 자료만 사용하고 외부에 공개하지 마세요.

## WSL 실행

프로젝트 루트에서 Python 3.12 기준으로 실행합니다. 기존 Django 서버는 별도 터미널에 둡니다.

```bash
cd ai_service
# 최초 설치 시 uv가 필요합니다. 기존 .venv312는 그대로 사용합니다.
if [ ! -d .venv312 ]; then
    uv venv --python 3.12 --seed .venv312
fi
source .venv312/bin/activate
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
- 승인·저장, 벡터 검색은 후속 단계입니다. 모델과 내부 자료는 각각 models/와 data/에 두고 Git에서 제외합니다.

## STEP 18 · 설치 환경 확인

WSL의 기본 Python이 3.14이면 고정된 pydantic-core 2.33.2 설치가 실패할 수 있습니다. AI 서버는 Python 3.12로 구성합니다. 기존 서버가 실행 중이면 새 터미널에서 확인하세요.

```bash
cd ~/bond_management_project/ai_service
source .venv312/bin/activate
python -m pip check
python check_env.py
```

torch와 huggingface-hub는 모델 설치 전에는 없어도 됩니다. GPU 조회는 드라이버에서 제공하는 정보만 읽습니다. CUDA 추론 가능 여부는 모델 설치 단계에서 별도로 검증합니다. 기존 .venv는 삭제하지 않아도 됩니다.

## STEP 20 · 로컬 Qwen 비교 분석

처음 설치하는 경우 [STEP 19](STEP19.md)로 가상 문서 추론을 먼저 확인하세요. 기존 서버는 Ctrl+C로 중지합니다. ai_service 폴더에서 실행하세요.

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

## STEP 21 · PDF와 이미지에서 원문 추출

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
