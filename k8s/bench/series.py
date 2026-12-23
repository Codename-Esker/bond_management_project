"""STEP 36-7-8 · five serial A/B checks in the kind lab."""
import fcntl
import re
import statistics as st
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECK = [sys.executable, "k8s/monitor/integrated.py", "check"]


def parse(text):
    if "PASS 2/2" not in text:
        raise ValueError("기존 테스트 결과 확인 필요")
    for letter, outcome in [("A", "DONE MATCH"), ("B", "REVIEW CHECK_ORIGINAL")]:
        ids = re.findall(letter + r" 접수 job_id=([a-f0-9]{32})\b", text)
        rows = re.findall(letter + " " + outcome + r" 대기/처리/전체 ms \(([0-9., ]+)\) PASS", text)
        if len(ids) != 1 or len(rows) != 1:
            raise ValueError(letter + " 판정 또는 출력 형식 확인 필요")
        wait, work, total = map(float, rows[0].split(","))
        if abs(wait + work - total) > 0.2 or total <= 0:
            raise ValueError("시간 합계 확인 필요")
        yield letter, ids[0], wait, work, total


def summary(rows, logs):
    print("===== 순차 분석 요약 · ms =====")
    print("판정 및 Redis·DB 대조 통과", len(rows), "건")
    for letter in "AB":
        group = [r for r in rows if r[0] == letter]
        totals = [r[4] for r in group]
        print(f"{letter} 전체 중앙값 {st.median(totals):.1f} · 최장 {max(totals):.1f} · "
              f"마지막 2회 평균 - 처음 2회 평균 {st.mean(totals[-2:])-st.mean(totals[:2]):+.1f}")
        matched = []
        for _, job, wait, work, total in group:
            values = re.findall(r"predict_done job_id=" + job + r" inference_ms=([0-9.]+)", logs)
            if len(values) == 1 and 0 < float(values[0]) <= work:
                matched.append((float(values[0]), work, total))
        print(f"{letter} 평균 대기 {st.mean(r[2] for r in group):.1f} · Qwen 로그 연결 {len(matched)}/{len(group)}")
        if matched:
            inference, work, total = zip(*matched)
            print(f"연결 건 평균 추론 {st.mean(inference):.1f} · 처리 중 추론 외 추정 {st.mean(work)-st.mean(inference):.1f}"
                  f" · 전체 시간 중 추론 {100*sum(inference)/sum(total):.1f}%")


def run():
    subprocess.run(CHECK, cwd=ROOT, check=True)
    start = int(time.time())
    rows = []
    for i in range(5):
        print(f"실습 {i+1}/5", flush=True)
        result = subprocess.run(["bash","k8s/document/run.sh","test"], cwd=ROOT,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode:
            print(result.stdout[-1500:])
            sys.exit("테스트 실패 · 추가 실행 중단")
        for row in parse(result.stdout):
            if any(row[1] == r[1] for r in rows):
                sys.exit("중복 작업 ID · 중단")
            rows.append(row)
            print(f"{row[0]} {row[1]} · 대기 {row[2]} · 처리 {row[3]} · 전체 {row[4]} ms", flush=True)
    end = int(time.time())
    logs = subprocess.run(["docker","logs","--tail","2000","bond_step29-ai-1"],
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    summary(rows, logs.stdout if not logs.returncode else "")
    print("마지막 수집 반영 대기 30초", flush=True)
    time.sleep(30)
    print(f"http://127.0.0.1:3000/d/bond-lab-gpu36/0856cfe?from={(start-30)*1000}&to={(end+30)*1000}")
    subprocess.run(CHECK, cwd=ROOT, check=True)


if __name__ == "__main__":
    try:
        with (Path.home()/".bond-series.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            run()
    except BlockingIOError:
        sys.exit("이미 실행 중입니다.")
    except KeyboardInterrupt:
        sys.exit("중단 · 이미 접수한 작업은 이력에서 확인하세요.")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
