"""STEP 36-7-7 · Single GPU WSL lab. Reuse the STEP 36-7-5 relay."""
import base64
import fcntl
import math
import subprocess
import sys
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from statistics import mean

from resource_graph import collect, configure, local_api, sample, show_dashboard

UID = "bond-lab-gpu36"
GPU = ["gpu_avg", "gpu_peak", "vram_peak_mib", "vram_percent", "temp_peak", "power_peak"]
CMD = ["nvidia-smi", "-i", "0", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
       "--format=csv,noheader,nounits", "-lms", "500"]


@contextmanager
def gpu_stream():
    samples = deque(maxlen=100)
    proc = subprocess.Popen(CMD, stdout=subprocess.PIPE, text=True, start_new_session=True)

    def read():
        for line in proc.stdout:
            try:
                values = tuple(map(float, line.split(",")))
            except ValueError:
                continue
            if len(values) == 5 and all(map(math.isfinite, values)) and values[2] > 0:
                samples.append((time.monotonic(), values))

    thread = Thread(target=read, daemon=True)
    thread.start()
    try:
        for _ in range(50):
            if samples:
                break
            if proc.poll() is not None:
                break
            time.sleep(.2)
        if not samples:
            sys.exit("GPU 0 수치 5종 미수신 · nvidia-smi 출력 확인")
        yield samples
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        thread.join(2)
        proc.stdout.close()


def metrics(samples):
    now = time.monotonic()
    recent = [(t, v) for t, v in samples.copy() if now-t <= 30]
    if not recent or now-recent[-1][0] > 5:
        sys.exit("GPU 표본이 5초 이상 갱신되지 않았습니다.")
    util, used, total, temp, power = zip(*(v for _, v in recent))
    values = [mean(util), max(util), max(used), max(100*u/t for u,t in zip(used,total)),
              max(temp), max(power)]
    return "".join(f"bond_lab_{key} {value:.4f}\n" for key,value in zip(GPU, values)).encode()


def snapshot(samples):
    data = base64.b64decode(sample()) + metrics(samples)
    return base64.b64encode(data) + b"\n"


def dashboard(api, create):
    titles = ["GPU 평균 사용률 (%)", "GPU 최대 사용률 (%)", "최대 VRAM (MiB)",
              "최대 VRAM 점유율 (%)", "GPU 최고 온도 (°C)", "GPU 최대 전력 (W)"]
    return show_dashboard(api, create, UID, "채권관리 · Kubernetes와 GPU 통합 측정", dict(zip(GPU, titles)))


def main(mode):
    if mode == "check":
        if not dashboard(local_api(), False):
            sys.exit("데이터 미확인 · 수집기와 Prometheus 상태 확인")
        return
    if mode not in ("run","restore"):
        sys.exit("python3 k8s/monitor/integrated.py run|check|restore")
    with (Path.home()/".bond-resource.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if mode == "restore":
            configure(False)
            return
        api = local_api()
        with gpu_stream() as samples:
            collect(api, lambda: snapshot(samples), dashboard, 10)


if __name__ == "__main__":
    try:
        main(sys.argv[1] if len(sys.argv)==2 else "")
    except KeyboardInterrupt:
        print("종료")
    except BlockingIOError:
        sys.exit("기존 자원 수집기를 먼저 Ctrl+C로 종료하세요.")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as e:
        sys.exit(f"점검 필요 · {e}")
