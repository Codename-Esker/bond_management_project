"""Kubernetes 전용 신규 Grafana 대시보드. 기존 19개 패널은 명시적인 upgrade로만 갱신합니다."""
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "docker/grafana"))
from alerts import local_api

SOURCE = "/api/datasources/proxy/uid/bond-prom/api/v1/query?"


def expressions(board):
    return [t["expr"] for p in board["panels"] for t in p["targets"]]


def get_or_create(api, board, create, message=None):
    """조회 실패 중 404이고 등록을 요청한 경우에만 새 화면을 만듭니다."""
    route = "/api/dashboards/uid/" + board["uid"]
    try:
        return api(route)
    except HTTPError as exc:
        exc.close()
        if not create or exc.code != 404:
            raise
    payload = {"dashboard": board, "overwrite": False}
    if message:
        payload["message"] = message
    api("/api/dashboards/db", payload)
    return api(route)


def upgrade_board(api, saved, desired):
    """기존 버전과 폴더를 보존합니다. 사용자 패널이나 다른 쿼리가 있으면 중단합니다."""
    board = saved["dashboard"]
    if board["uid"] != desired["uid"] or board["title"] != desired["title"]:
        sys.exit("기존 대시보드의 UID와 제목을 확인하세요.")
    by_id = {p["id"]: p for p in board["panels"]}
    if len(board["panels"]) != 19 or set(by_id) != set(range(1, 20)):
        sys.exit("기본 19개 패널의 대시보드만 갱신할 수 있습니다.")
    for panel in desired["panels"][:-1]:
        i = panel["id"]
        old = by_id[i]
        expected = [t["expr"] for t in panel["targets"]]
        if i in (4, 19):
            role = "business" if i == 4 else "practice"
            expected = [f'k8s_bond_{role}_worker_recent_pong{{job="k8s-pipeline"}}']
        if [t["expr"] for t in old["targets"]] != expected:
            sys.exit("수정된 패널의 쿼리가 있습니다. 덮어쓰지 않았습니다.")
        old["gridPos"] = panel["gridPos"]
        if i in (4, 19):
            for key in ("title", "description", "targets"):
                old[key] = panel[key]
            old["fieldConfig"]["defaults"]["mappings"] = panel["fieldConfig"]["defaults"]["mappings"]
    board["panels"].append(desired["panels"][-1])
    api("/api/dashboards/db", {"dashboard": board, "folderUid": saved["meta"].get("folderUid", ""),
        "overwrite": False, "message": "STEP 37 워커 상태 이력 추가"})
    return api("/api/dashboards/uid/" + board["uid"])


def run(api, create, upgrade=False):
    desired = json.loads((HERE / "dashboard.json").read_text(encoding="utf8"))
    if desired["uid"] != "bond-k8s-37":
        raise SystemExit("대시보드 UID를 확인하세요.")
    expected = expressions(desired)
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
    saved = get_or_create(api, desired, create, "STEP 37 역할별 워커")
    if upgrade and len(saved["dashboard"]["panels"]) == 19:
        saved = upgrade_board(api, saved, desired)
    board = saved["dashboard"]
    if (board["uid"] != desired["uid"] or board["title"] != desired["title"]
            or len(board["panels"]) != len(desired["panels"]) or expressions(board) != expected):
        raise SystemExit("구성 불일치 · 기본 19개 화면은 dashboard.py upgrade 로 갱신하세요.")
    for index in (4, 5, 6, 7, 12, 13):
        print(desired["panels"][index]["title"], f"{results[expected[index]]:.2f} ms" if index>=12 else int(results[expected[index]]))
    print("PASS · 패널", len(board["panels"]), "개")
    print("http://127.0.0.1:3000" + saved["meta"]["url"])


if __name__ == "__main__":
    if sys.argv[1:] not in (["deploy"], ["check"], ["upgrade"]):
        sys.exit("python3 k8s/monitor/dashboard.py deploy | check | upgrade")
    try:
        run(local_api(), sys.argv[1] == "deploy", sys.argv[1] == "upgrade")
    except HTTPError as exc:
        exc.close()
        sys.exit(f"Grafana HTTP {exc.code} · {exc.url.split('?')[0]} · 기존 관리자 설정과 데이터 소스를 확인하세요.")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        sys.exit(f"{type(exc).__name__} · Grafana 실행 상태와 STEP 35 설정을 확인하세요.")
