"""Qwen을 서버 프로세스당 한 번만 로드하고 GPU 요청을 직렬 처리합니다."""
from pathlib import Path
from threading import Lock
from time import perf_counter
from .job_log import job_id, log

MODEL = "Qwen/Qwen3-4B-Instruct-2507"
CACHE = Path(__file__).resolve().parents[1] / "models"
_lock = Lock()
_loaded = None


class ModelError(Exception):
    pass


def model_loaded():
    return _loaded is not None


def load_model(local_only=True):
    import torch
    if not torch.cuda.is_available():
        raise ModelError("CUDA를 확인하세요. python check_env.py로 GPU를 점검할 수 있습니다.")
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    options = dict(cache_dir=CACHE, local_files_only=local_only)
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                               bnb_4bit_compute_dtype=torch.float16)
    tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
    model = AutoModelForCausalLM.from_pretrained(
        MODEL, **options, quantization_config=quant, device_map={"": 0},
        dtype=torch.float16, use_safetensors=True,
    ).eval()
    return tokenizer, model


def generate(tokenizer, model, prompt):
    import torch
    inputs = tokenizer.apply_chat_template(
        [{"role": "user", "content": prompt}], add_generation_prompt=True,
        tokenize=True, return_tensors="pt", return_dict=True,
    ).to("cuda:0")
    torch.cuda.synchronize()
    start = perf_counter()
    with torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=192, do_sample=False,
                                temperature=1.0, top_p=1.0, top_k=50)
    torch.cuda.synchronize()
    elapsed = perf_counter() - start
    answer = tokenizer.decode(output[0, inputs.input_ids.shape[1]:], skip_special_tokens=True)
    return answer, round(elapsed, 2)


def infer(prompt):
    global _loaded
    with _lock:
        reused = model_loaded()
        log.info("predict_start job_id=%s reused=%s", job_id.get(), reused)
        try:
            if not reused:
                _loaded = load_model()
                log.info("model_ready job_id=%s", job_id.get())
            answer, seconds = generate(*_loaded, prompt)
        except (ModelError, ImportError, OSError, RuntimeError) as exc:
            log.error("predict_error job_id=%s error_type=%s", job_id.get(), type(exc).__name__)
            if isinstance(exc, ModelError):
                raise
            if isinstance(exc, ImportError):
                raise ModelError("GPU 패키지를 확인하세요. requirements-gpu.txt 설치가 필요합니다.") from exc
            if isinstance(exc, OSError):
                raise ModelError("로컬 모델을 확인하세요. 서버 종료 후 python run_qwen.py를 실행하세요.") from exc
            raise ModelError("GPU 실행 실패. 가용 메모리와 CUDA 환경을 확인하세요.") from exc
        log.info("predict_done job_id=%s inference_ms=%.1f", job_id.get(), seconds * 1000)
        return answer, seconds, reused
