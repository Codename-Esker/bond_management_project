"""M05. 모델 실행 락과 별도로 짧게 집계한다. 프롬프트와 응답은 보관하지 않는다."""
from threading import Lock

_lock = Lock()
_totals = {"document": (0, 0.0), "manual": (0, 0.0)}


def record(kind, seconds):
    with _lock:
        count, total = _totals[kind]
        _totals[kind] = count + 1, total + seconds


def render():
    with _lock:
        snapshot = _totals.copy()
    lines = [
        "# HELP bond_qwen_inference_seconds Successful Qwen generation time excluding model loading.",
        "# TYPE bond_qwen_inference_seconds summary",
    ]
    for kind, (count, total) in snapshot.items():
        lines.append(f'bond_qwen_inference_seconds_count{{kind="{kind}"}} {count}')
        lines.append(f'bond_qwen_inference_seconds_sum{{kind="{kind}"}} {total:.6f}')
    return "\n".join(lines) + "\n"
