"""가상 변제계획서 2종으로 FastAPI 직접 호출과 전용 Celery 큐를 비교합니다."""
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from statistics import median
from time import perf_counter

from celery import Celery
from celery.contrib.testing.worker import start_worker
from celery.result import allow_join_result
from redis import Redis

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from config.celery import broker
from customers.ai_client import call_ai
from customers.models import ScanJob

base = broker.rsplit("/", 1)[0]
bench = Celery("benchmark", broker=base + "/13", backend=base + "/14")
bench.conf.update(task_default_queue="bond_bench", worker_prefetch_multiplier=1,
                  worker_enable_remote_control=False, result_expires=120,
                  task_publish_retry=False, broker_connection_retry_on_startup=False,
                  broker_transport_options={"global_keyprefix": "bondbench:"},
                  result_backend_transport_options={"global_keyprefix": "bondbench:"})

TEXT = """변제계획서
사건번호 2026개회00001
월 변제금 300,000원
변제횟수 36회
총 변제예정액 10,800,000원"""
CASES = {"A": TEXT + "\n당사 배정액 1,800,000원", "B": TEXT}


def analyze(case):
    response = call_ai("/document/compare", {"text": CASES[case]})
    truth = {"사건번호": "2026개회00001", "월 변제금": 300000, "변제횟수": 36,
             "총 변제예정액": 10800000, "당사 배정액": 1800000 if case == "A" else None}
    rules = response.get("rules", {})
    expected_review = [] if case == "A" else ["당사 배정액"]
    valid = (rules.get("fields") == truth and rules.get("amount_check") == "일치"
             and response.get("ai") == truth and response.get("review") == expected_review)
    if not valid:
        fields = response.get("ai")
        if not isinstance(fields, dict):
            return "MISMATCH · AI 응답 없음 또는 형식 오류"
        wrong = [name for name, value in truth.items() if name not in fields or fields[name] != value]
        return "MISMATCH · " + (", ".join(wrong) or "규칙·검산·검토 목록 확인")
    return "MATCH" if case == "A" else "CHECK_ORIGINAL"


@bench.task(name="bond.benchmark", shared=False)
def queued(case):
    return analyze(case)


def measure(mode, case):
    start = perf_counter()
    if mode == "직접":
        value = analyze(case)
        accepted = None
    else:
        job = queued.apply_async(args=[case], expires=180)
        accepted = (perf_counter() - start) * 1000
        with allow_join_result():
            value = job.get(timeout=170)
    elapsed = (perf_counter() - start) * 1000
    if accepted is not None:
        job.forget()
    ack = "-" if accepted is None else f"{accepted:.1f}"
    print(f"{mode} {case} | 큐 접수 {ack} ms | 결과 수신 {elapsed:.1f} ms | {value}", flush=True)
    if value.startswith("MISMATCH"):
        raise SystemExit("정답 불일치 또는 AI 응답 오류 · 속도 비교 중단")
    return elapsed, accepted


def burst(pool, cases, mode):
    # 각 호출자가 준비된 뒤 동일 시각부터 마지막 결과까지 측정합니다.
    clock = []
    gate = Barrier(len(cases), action=lambda: clock.append(perf_counter()), timeout=20)

    def request(case):
        gate.wait()
        ack = None
        if mode == "직접":
            value = analyze(case)
        else:
            job = queued.apply_async(args=[case], expires=180)
            ack = (perf_counter() - clock[0]) * 1000
            value = job.get(timeout=170)
        received = (perf_counter() - clock[0]) * 1000
        if ack is not None:
            job.forget()
        expected = "MATCH" if case == "A" else "CHECK_ORIGINAL"
        if value != expected:
            raise ValueError(f"{case} 예상 {expected}, 수신 {value}")
        return received, ack

    futures = [pool.submit(request, case) for case in cases]
    rows = []
    for case, future in zip(cases, futures):
        try:
            rows.append(future.result())
        except Exception as error:
            reason = str(error) if isinstance(error, ValueError) else type(error).__name__
            raise SystemExit(f"{mode} {case} 오류 · {reason} · 이후 측정 중단") from None
    delay = [row[0] for row in rows]
    ack = [row[1] for row in rows if row[1] is not None]
    print(f"{mode} {cases} | {len(rows)}/{len(cases)} 일치 | 첫 결과 {min(delay):.1f} ms"
          f" · 마지막 {max(delay):.1f} ms", flush=True)
    return delay, ack


def load_test():
    with ThreadPoolExecutor(max_workers=4) as pool, allow_join_result():
        for size in (2, 4):
            stats = {mode: ([], [], []) for mode in ("직접", "비동기")}
            for cases, order in [("AB" * (size // 2), list(stats)),
                                 ("BA" * (size // 2), list(reversed(stats)))]:
                for mode in order:
                    ensure_idle()
                    delay, ack = burst(pool, cases, mode)
                    latencies, receipts, last = stats[mode]
                    latencies.extend(delay)
                    receipts.extend(ack)
                    last.append(max(delay))
            print(f"동시 {size}건 요약 · 각 방식 2회")
            for mode, (latencies, receipts, last) in stats.items():
                print(f"{mode} | 결과 중앙값 {median(latencies):.1f} ms"
                      f" · 최장 {max(latencies):.1f} ms · 묶음 완료 평균 {sum(last)/len(last):.1f} ms")
                if receipts:
                    print(f"비동기 접수 중앙값 {median(receipts):.1f} ms · 최장 {max(receipts):.1f} ms")
    print("정답 대조 24/24 일치 · 동시 요청 실험 완료")


def ensure_idle():
    if ScanJob.objects.filter(status__in=["QUEUED", "RUNNING"]).exists() or Redis.from_url(broker).llen("celery"):
        raise SystemExit("기존 분석 작업을 확인하세요.")


def run():
    ensure_idle()
    print("예열 중 · 아래 첫 2건은 집계 제외", flush=True)
    with start_worker(bench, pool="solo", concurrency=1, perform_ping_check=False,
                      loglevel="ERROR", shutdown_timeout=180):
        measure("직접", "A")
        measure("비동기", "A")
        if sys.argv[1:] == ["load-test"]:
            return load_test()
        times = {"직접": [], "비동기": []}
        receipts = []
        print("본 측정 · 가상 문서 A 전체 기재 / B 배정액 미기재", flush=True)
        for case, order in [("A", times), ("B", reversed(times)), ("B", times), ("A", reversed(times))]:
            for mode in order:
                elapsed, accepted = measure(mode, case)
                times[mode].append(elapsed)
                if accepted is not None:
                    receipts.append(accepted)
        print("정답 대조 8/8 일치")
        for mode, values in times.items():
            print(f"{mode} 결과 수신 중앙값 {median(values):.1f} ms · 범위 {min(values):.1f}~{max(values):.1f} ms")
        print(f"비동기 큐 접수 중앙값 {median(receipts):.1f} ms")
        print(f"결과 수신 중앙값 차이(비동기 - 직접) {median(times['비동기'])-median(times['직접']):+.1f} ms")


if __name__ == "__main__":
    lock = Redis.from_url(base + "/13").lock("bondbench:lock", timeout=2100, blocking=False)
    if not lock.acquire():
        raise SystemExit("다른 실험 실행 중 또는 이전 실험 잠금 만료 대기 중")
    try:
        run()
    finally:
        lock.release()
