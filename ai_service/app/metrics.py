"""현재 프로세스 상태를 읽는다. 모델 로딩이나 추론은 실행하지 않는다."""
from time import process_time

from fastapi import Response
from .model_loader import model_loaded
from .inference_metrics import render


async def metrics():
    body = (
        "# HELP bond_process_cpu_seconds_total CPU seconds used by this server process.\n"
        "# TYPE bond_process_cpu_seconds_total counter\n"
        f"bond_process_cpu_seconds_total {process_time():.6f}\n"
        "# HELP bond_qwen_loaded Whether the Qwen model is loaded in this process.\n"
        "# TYPE bond_qwen_loaded gauge\n"
        f"bond_qwen_loaded {int(model_loaded())}\n"
    )
    return Response(body + render(), media_type="text/plain; version=0.0.4; charset=utf-8",
                    headers={"Cache-Control": "no-store"})
