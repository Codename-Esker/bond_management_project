"""STEP 19: 가상 변제계획서 한 건으로 로컬 GPU 추론을 확인합니다."""
import json
from pathlib import Path
from time import perf_counter

MODEL = "Qwen/Qwen3-4B-Instruct-2507"
CACHE = Path(__file__).resolve().parent / "models"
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
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    print("모델 준비 중:", MODEL, flush=True)
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                bnb_4bit_compute_dtype=torch.float16)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, cache_dir=CACHE)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL, cache_dir=CACHE, quantization_config=quant, device_map={"": 0},
        dtype=torch.float16, use_safetensors=True,
    ).eval()
    prompt = ("다음 문서에서 " + ", ".join(EXPECTED) + " 항목만 JSON 객체로 출력하세요. "
              "사건번호는 문자열, 금액과 횟수는 단위와 쉼표 없는 정수로 씁니다. "
              "없는 값은 null입니다. 설명과 마크다운은 생략하세요.\n" + SAMPLE)
    inputs = tokenizer.apply_chat_template(
        [{"role": "user", "content": prompt}], add_generation_prompt=True,
        tokenize=True, return_tensors="pt", return_dict=True,
    ).to("cuda:0")
    torch.cuda.synchronize()
    start = perf_counter()
    with torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=192, do_sample=False)
    torch.cuda.synchronize()
    elapsed = perf_counter() - start
    answer = tokenizer.decode(output[0, inputs.input_ids.shape[1]:], skip_special_tokens=True)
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
