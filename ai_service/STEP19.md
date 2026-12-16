# STEP 19 · Qwen 한국어 문서 추론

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
