"""Kubernetes 전용 신규 Grafana 대시보드. 같은 UID의 기존 화면은 수정하지 않습니다."""
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "docker/grafana"))
from alerts import local_api

DASH = json.loads((HERE / "dashboard.json").read_text(encoding="utf8"))
ROUTE = "/api/dashboards/uid/bond-k8s-36"
SOURCE = "/api/datasources/proxy/uid/bond-prom/api/v1/query?"


def expressions(board):
    return [t["expr"] for p in board["panels"] for t in p["targets"]]


def run(api, create):
    if DASH["uid"] != "bond-k8s-36":
        raise SystemExit("대시보드 UID를 확인하세요.")
    expected = expressions(DASH)
    results = {}
    for expr in dict.fromkeys(expected):
        response = api(SOURCE + urlencode({"query": expr}))
        rows = response["data"]["result"]
        if len(rows) != 1:
            raise SystemExit(f"데이터 수집 점검 필요 · 응답 {len(rows)}개 · {expr}")
        results[expr] = float(rows[0]["value"][1])
    if any(results[x] != 1 for x in expected[:2]):
        raise SystemExit("Kubernetes 수집 대상 확인 필요")
    print("Grafana → Prometheus 조회 성공", len(results), "종")
    try:
        saved = api(ROUTE)
    except HTTPError as exc:
        if exc.code != 404 or not create:
            raise
        api("/api/dashboards/db", {"dashboard": DASH, "overwrite": False,
                                   "message": "STEP 36-7-3 Kubernetes 문서 분석"})
        saved = api(ROUTE)
    board = saved["dashboard"]
    if board["uid"] != DASH["uid"] or board["title"] != DASH["title"] or expressions(board) != expected:
        raise SystemExit("같은 UID의 대시보드 구성이 다릅니다. 덮어쓰지 않았습니다.")
    for index in (4, 5, 6, 7, 12, 13):
        print(DASH["panels"][index]["title"], f"{results[expected[index]]:.2f} ms" if index>=12 else int(results[expected[index]]))
    print("PASS · 패널", len(board["panels"]), "개")
    print("http://127.0.0.1:3000" + saved["meta"]["url"])


if __name__ == "__main__":
    if sys.argv[1:] not in (["deploy"], ["check"]):
        sys.exit("python3 k8s/monitor/dashboard.py deploy 또는 check")
    try:
        run(local_api(),sys.argv[1]=="deploy")
    except HTTPError as exc:
        sys.exit(f"Grafana HTTP {exc.code} · {exc.url.split('?')[0]} · 기존 관리자 설정과 데이터 소스를 확인하세요.")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        sys.exit(f"{type(exc).__name__} · Grafana 실행 상태와 STEP 35 설정을 확인하세요.")
