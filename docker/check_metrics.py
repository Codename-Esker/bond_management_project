"""로컬 Prometheus가 실제로 수집한 최근 up 값을 확인한다."""
import json
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen

url = "http://127.0.0.1:9090/api/v1/query?query=up"
expected = {"prometheus", "django", "fastapi", "pipeline"}


def read_status():
    with urlopen(url, timeout=2) as response:
        rows = json.load(response)["data"]["result"]
    return {row["metric"]["job"]: row["value"][1] for row in rows}


if __name__ == "__main__":
    for attempt in range(31):
        try:
            status = read_status()
        except (URLError, OSError, ValueError, KeyError, TypeError):
            status = {}
        if all(status.get(job) == "1" for job in expected):
            for job in sorted(expected):
                print(f"{job} UP · up=1")
            break
        if attempt < 30:
            sleep(1)
    else:
        for job in sorted(expected):
            print(job, status.get(job, "미수집"))
        raise SystemExit("수집 미확인 · http://127.0.0.1:9090/targets 에서 오류를 확인하세요.")
