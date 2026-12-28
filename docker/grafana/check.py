"""최초 관리자 암호를 로컬에 생성하고 Grafana 경유로 수집 상태를 확인합니다."""
import base64
import json
import secrets
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

path = Path.home() / ".config/bond-step29/grafana.env"
url = "http://127.0.0.1:3000"
client = build_opener(ProxyHandler({}))


def init():
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.touch(mode=0o600, exist_ok=False)
        path.write_text("GF_SECURITY_ADMIN_PASSWORD=" + secrets.token_hex(20) + "\n")
    if not path.stat().st_size:
        sys.exit("Grafana 설정 파일이 비어 있습니다.")
    print("Grafana 관리자 설정 위치", path)


def get(route, token):
    req = Request(url + route, headers={"Authorization": "Basic " + token})
    with client.open(req, timeout=4) as response:
        return json.load(response)


def check():
    if not path.exists():
        sys.exit("bash bond-docker.sh grafana 를 먼저 실행하세요.")
    pwd = path.read_text().strip().partition("=")[2]
    token = base64.b64encode(("admin:" + pwd).encode()).decode()
    for _ in range(15):
        try:
            board = get("/api/dashboards/uid/bond-ai", token)["dashboard"]
            data = get("/api/datasources/proxy/uid/bond-prom/api/v1/query?query=up", token)
            jobs = {r["metric"]["job"] for r in data["data"]["result"] if r["value"][1] == "1"}
            if board["uid"] == "bond-ai" and {"django","fastapi","prometheus","pipeline"} <= jobs:
                print("Grafana OK · Prometheus 4/4 UP ·", url + "/d/bond-ai/overview")
                return
        except HTTPError as e:
            e.close()
            if e.code in (401, 403):
                sys.exit("Grafana 관리자 인증을 확인하세요. 암호 변경 시 로컬 설정도 갱신하세요.")
        except (OSError, ValueError, KeyError, TypeError):
            pass
        time.sleep(2)
    sys.exit("대시보드 또는 데이터 연결 미확인 · bash bond-docker.sh health 로 점검하세요.")


if __name__ == "__main__":
    init() if sys.argv[1:] == ["init"] else check()
