"""로컬 GPU 전용 실험. 고정 가상 문서만 쓰며 API나 업무 DB에 연결하지 않는다."""
from statistics import mean, median
from time import perf_counter

from .document.compare import make_prompt, parse_answer
from .document.service import analyze_document
from .model_loader import generate, load_model, ModelError


def sample(case, monthly, count, total, share):
    truth = {"사건번호": case, "월 변제금": monthly, "변제횟수": count,
             "총 변제예정액": total, "당사 배정액": share}
    text = (f"변제계획서\n사건번호 {case}\n월 변제금 {monthly:,}원\n"
            f"변제횟수 {count}회\n총 변제예정액 {total:,}원")
    if share is not None:
        text += f"\n당사 배정액 {share:,}원"
    return text, truth


DOCS = {
    "A": sample("2026개회00001", 300000, 36, 10800000, 1800000),
    "B": sample("2026개회00002", 250000, 24, 6000000, None),
    "C": sample("2026개회00003", 420000, 60, 25200000, 3200000),
    "D": sample("2026개회00004", 150000, 48, 7200000, None),
}


def pair(tokenizer, model, prompts):
    import torch
    chats = [[{"role": "user", "content": prompt}] for prompt in prompts]
    inputs = tokenizer.apply_chat_template(chats, add_generation_prompt=True,
        tokenize=True, padding=True, return_tensors="pt", return_dict=True).to("cuda:0")
    with torch.inference_mode():
        result = model.generate(**inputs, max_new_tokens=192, do_sample=False,
                                temperature=1.0, top_p=1.0, top_k=50)
    torch.cuda.synchronize()
    return tokenizer.batch_decode(result[:, inputs.input_ids.shape[1]:], skip_special_tokens=True)


def check(keys, answers):
    if len(answers) != len(keys):
        raise ValueError("반환 문서 수 오류")
    for key, answer in zip(keys, answers):
        try:
            fields = parse_answer(answer)
        except ValueError:
            raise ValueError(f"{key} JSON 또는 필드 형식 오류") from None
        errors = [k for k, v in DOCS[key][1].items() if fields[k] != v]
        if errors:
            raise ValueError(f"{key} 불일치 · " + ", ".join(errors))


def measure(keys, size, tokenizer, model):
    start = perf_counter()
    elapsed = []
    for i in range(0, len(keys), size):
        group = keys[i:i + size]
        prompts = [make_prompt(DOCS[k][0]) for k in group]
        if size == 1:
            answers = [generate(tokenizer, model, prompts[0])[0]]
        else:
            answers = pair(tokenizer, model, prompts)
        check(group, answers)
        elapsed.extend([(perf_counter() - start) * 1000] * len(group))
    return elapsed


def main():
    import torch
    for text, expected in DOCS.values():
        rules = analyze_document(text)
        if rules.get("fields") != expected or rules.get("amount_check") != "일치":
            raise ValueError("가상 문서 규칙 검증 실패")
    print("로컬 Qwen 로딩 중")
    tokenizer, model = load_model(local_only=True)
    tokenizer.padding_side = "left"
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    print(torch.cuda.get_device_name(0), "· 예열 4건 제외")
    for size in (1, 2):
        measure("AB", size, tokenizer, model)
    stats = {1: [], 2: []}
    peak = {1: [], 2: []}
    for keys, order in (("ABCD", (1, 2)), ("DCBA", (2, 1))):
        for size in order:
            torch.cuda.reset_peak_memory_stats()
            times = measure(keys, size, tokenizer, model)
            memory = torch.cuda.max_memory_allocated() / 2**30
            stats[size].append(times)
            peak[size].append(memory)
            print(f"{size}건씩 {keys} · 4/4 일치 · 첫 결과 {times[0]:.1f} ms"
                  f" · 마지막 {times[-1]:.1f} ms · 최대 할당 {memory:.2f} GiB")
    print("정답 대조 16/16 일치 · 측정 요약")
    for size, runs in stats.items():
        print(f"{size}건씩 · 첫 결과 평균 {mean(r[0] for r in runs):.1f} ms"
              f" · 개별 중앙값 {median(t for r in runs for t in r):.1f} ms"
              f" · 4건 완료 평균 {mean(r[-1] for r in runs):.1f} ms"
              f" · 최대 할당 {max(peak[size]):.2f} GiB")
    for index, label in [(0, "첫 결과"), (-1, "4건 완료")]:
        ratio = sum(r[index] for r in stats[2]) / sum(r[index] for r in stats[1])
        print(f"{label} 시간 변화(2건씩 대 1건씩) {(ratio-1)*100:+.1f}% · 음수면 단축")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, ModelError, RuntimeError) as exc:
        raise SystemExit(f"비교 실험 중단 · {exc}") from None
