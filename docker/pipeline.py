"""Prometheus에 실제로 저장된 M01~M12 값을 터미널에서 조회한다."""
import json
from urllib.parse import urlencode
from urllib.request import urlopen

query = '{__name__=~"bond_(scan|queue|worker|qwen_inference)_.*",job=~"pipeline|fastapi"}'
url = "http://127.0.0.1:9090/api/v1/query?" + urlencode({"query": query})


def mean(data, name, kind=""):
    count = int(data[name + "_count", kind])
    total = data[name + "_sum", kind]
    return f"{total * 1000 / count:.1f} ms ({count}건)" if count else "측정 전 (0건)"


def main():
    with urlopen(url, timeout=4) as response:
        rows = json.load(response)["data"]["result"]
    data = {}
    for row in rows:
        labels = row["metric"]
        label = labels.get("kind", labels.get("status", ""))
        data[labels["__name__"], label] = float(row["value"][1])

    print("M01  등록 요청", int(data["bond_scan_requests_total", ""]), "건")
    print("M02  종료", " · ".join(f'{s} {int(data["bond_scan_finished_total", s])}건'
                              for s in ("DONE", "REVIEW", "FAILED")))
    ok = data["bond_queue_read_ok", ""] == 1
    print("M03  Redis 대기", str(int(data["bond_queue_depth", ""])) + "건" if ok else "조회 실패")
    print("M04  평균 대기", mean(data, "bond_scan_wait_seconds"))
    print("M05  평균 Qwen 추론 · 문서", mean(data, "bond_qwen_inference_seconds", "document"))
    print("     평균 Qwen 추론 · 매뉴얼", mean(data, "bond_qwen_inference_seconds", "manual"))
    print("M06  평균 전체", mean(data, "bond_scan_total_seconds"))
    print("M07  Redis 대기열 조회", "성공" if ok else "실패")
    pong = data.get(("bond_worker_recent_pong", ""))
    print("M08  Worker 최근 75초", {1: "응답 확인", 0: "응답 미확인"}.get(pong, "조회 불가"))
    print("M09  분석 실행 중", int(data["bond_scan_running", ""]), "건")
    print("M10  60초 이상 대기", int(data["bond_scan_long_wait", ""]), "건",
          "· 별도 만료 의심", int(data["bond_scan_stale", ""]), "건")
    count = int(data["bond_scan_finished_5m", ""])
    ratio = f'{data["bond_scan_failure_percent_5m", ""]:.1f}%' if count else "종료 작업 없음"
    print("M11  최근 5분 실패율", ratio)
    print(f'M12  최근 5분 처리량 {data["bond_scan_per_minute_5m", ""]:.2f}건/분 (종료 {count}건)')
    if not ok:
        raise SystemExit("Redis 연결을 확인하세요. bash bond-docker.sh queue-check")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, TypeError):
        raise SystemExit("지표 수집 미확인 · 15초 뒤 재시도하거나 /targets 를 확인하세요.") from None
