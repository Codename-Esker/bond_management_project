"""STEP 19: 가상 변제계획서 한 건으로 로컬 GPU 추론을 확인합니다."""
import json
from app.model_loader import MODEL, load_model, generate
from app.document.compare import make_prompt

SAMPLE = """변제계획서
사건번호 2026개회00001
월 변제금 300,000원
변제횟수 36회
총 변제예정액 10,800,000원"""
EXPECTED = {
    "사건번호": "2026개회00001", "월 변제금": 300000, "변제횟수": 36,
    "총 변제예정액": 10800000, "당사 배정액": None,
}


def compare(answer):
    result = json.loads(answer)
    if not isinstance(result, dict) or result.keys() != EXPECTED.keys():
        raise ValueError("JSON 항목 구성이 다릅니다.")
    return [key for key, value in EXPECTED.items()
            if type(result[key]) is not type(value) or result[key] != value]


def main():
    import torch
    if not torch.cuda.is_available():
        raise SystemExit("CUDA를 사용할 수 없습니다. 모델 다운로드 전에 python check_env.py로 확인하세요.")
    print("GPU:", torch.cuda.get_device_name(0), "· CUDA:", torch.version.cuda)
    print("모델 준비 중:", MODEL, flush=True)
    tokenizer, model = load_model(local_only=False)
    answer, elapsed = generate(tokenizer, model, make_prompt(SAMPLE))
    print(answer)
    print(f"생성 시간 {elapsed:.2f}초 · 최대 GPU 할당량 {torch.cuda.max_memory_allocated()/2**30:.2f} GiB")
    try:
        errors = compare(answer)
    except ValueError as exc:
        raise SystemExit(f"출력 형식 확인 필요: {exc}") from exc
    if errors:
        raise SystemExit("원문 대조 필요: " + ", ".join(errors))
    print("가상 문서 1건 · 5개 항목 일치")


if __name__ == "__main__":
    main()
