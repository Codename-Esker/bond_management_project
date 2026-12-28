"""Grafana에 전용 Discord 연락처를 사용하는 규칙만 추가한다. 기존 자원은 변경하지 않는다."""
import base64
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = "http://127.0.0.1:3000"
API = "/api/v1/provisioning"
CONTACT = "Bond-Discord"
FOLDER = "bond-ops-35"  # 기존 UID는 유지합니다.
FOLDER_TITLE = "Bond Operations"
GROUP = "bond-health"
SOURCE = "bond-prom"
# 모든 식은 이상이 있으면 양수가 되는 단일 시계열이다.
RULES = [
    ("targets", "수집 대상 이상", '4 - (sum(up{job=~"django|fastapi|pipeline|prometheus"}) or vector(0))',
     "2m", "Prometheus 수집 대상 4개의 연결 상태를 확인하세요."),
    ("redis", "Redis 조회 실패", '1 - max(bond_queue_read_ok{job="pipeline"})',
     "1m", "Redis 대기열 조회가 실패했습니다. queue-check 로 확인하세요."),
    ("worker", "워커 응답 지연", '1 - max(bond_worker_recent_pong{job="pipeline"})',
     "1m", "최근 75초 응답 표식이 없습니다. 워커와 Redis 상태를 확인하세요."),
    ("wait", "문서 처리 지연", 'max(bond_scan_long_wait{job="pipeline"}) + max(bond_scan_stale{job="pipeline"})',
     "1m", "장시간 대기 또는 만료 의심 작업이 있습니다. history 로 확인하세요."),
    ("failed", "문서 분석 반복 실패",
     'round(max(bond_scan_finished_5m{job="pipeline"}) * (max(bond_scan_failure_percent_5m{job="pipeline"}) or vector(0)) / 100) - 1',
     "0s", "최근 5분간 분석 실패가 2건 이상입니다. history 로 결과 코드를 확인하세요."),
]


# Compose의 5개 규칙과 별도 그룹으로 관리합니다. 실습 워커는 알림 대상이 아닙니다.
BUSINESS = 'k8s_bond_business_worker_recent_pong{job="k8s-pipeline"}'
REDIS = 'k8s_bond_queue_read_ok{job="k8s-pipeline"}'
K8S_RULES = [
    ("worker", "Kubernetes 업무 워커 미응답", f"1 - max({BUSINESS})", "1m",
     "업무 워커 응답이 없습니다. bond-pg-worker와 작업 대기열을 확인하세요."),
    ("redis", "Kubernetes Redis 조회 실패", f"1 - max({REDIS})", "1m",
     "업무용 Redis에 연결할 수 없습니다. 워커 상태를 판정할 수 없습니다."),
    ("missing", "Kubernetes 워커 지표 누락",
     f"max(absent({REDIS})) or (max(absent({BUSINESS})) and (max({REDIS}) == 1)) or vector(0)",
     "1m", "Prometheus 수집 대상, 웹 서버와 Redis 응답 표식 조회를 확인하세요."),
]


def discord_template():
    """연락처의 Message 필드용. 웹훅 주소를 읽거나 변경하지 않습니다."""
    return """{{ range .Alerts.Firing }}🔴 장애 발생 · {{ .Labels.alertname }}
{{ .Annotations.summary }}
{{ end }}{{ range .Alerts.Resolved }}🟢 경보 해제 · {{ .Labels.alertname }}
{{ if or (eq .Labels.grafana_state_reason "NoData") (eq .Labels.grafana_state_reason "MissingSeries") }}지표 수집이 끊겼습니다. 실제 복구 여부를 확인하세요.
{{ else if eq .Labels.alertname "Bond · Kubernetes 워커 지표 누락" }}지표 누락 조건이 해제되었습니다. 업무 워커와 Redis 상태도 확인하세요.
{{ else if or (eq .Labels.alertname "Bond · Kubernetes 업무 워커 미응답") (eq .Labels.alertname "Bond · 워커 응답 지연") }}워커 응답 경보가 해제되었습니다. 대기 중인 문서의 처리 결과도 확인하세요.
{{ else if or (eq .Labels.alertname "Bond · Kubernetes Redis 조회 실패") (eq .Labels.alertname "Bond · Redis 조회 실패") }}Redis 조회 실패 경보가 해제되었습니다. 대기열 추이를 확인하세요.
{{ else }}해당 경보의 발생 조건이 해제되었습니다. 대시보드에서 최근 추이를 확인하세요.
{{ end }}{{ end }}"""


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def local_api():
    path = Path.home() / ".config/bond-step29/grafana.env"
    pwd = path.read_text().strip().partition("=")[2]
    if not pwd or "\n" in pwd:
        sys.exit("Grafana 관리자 설정을 확인하세요.")
    auth = base64.b64encode(("admin:" + pwd).encode()).decode()
    client = build_opener(ProxyHandler({}), LocalOnly())

    def call(route, body=None, method=None):
        data = None if body is None else json.dumps(body).encode()
        req = Request(ROOT + route, data=data, method=method, headers={"Authorization": "Basic " + auth,
                      "Content-Type": "application/json", "X-Disable-Provenance": "true"})
        with client.open(req, timeout=10) as result:
            return json.load(result)
    return call


def rule(key, title, expr, duration, summary):
    a = dict(refId="A", datasourceUid=SOURCE, queryType="",
             relativeTimeRange={"from": 300, "to": 0},
             model=dict(refId="A", datasource={"type": "prometheus", "uid": SOURCE},
                        expr=expr, instant=True, range=False, intervalMs=10000, maxDataPoints=43200))
    b = dict(refId="B", datasourceUid="__expr__", queryType="",
             relativeTimeRange={"from": 0, "to": 0},
             model=dict(refId="B", datasource={"type": "__expr__", "uid": "__expr__"},
                        type="threshold", expression="A", intervalMs=1000, maxDataPoints=43200,
                        conditions=[dict(type="query", evaluator=dict(type="gt", params=[0]),
                                         operator=dict(type="and"), query=dict(params=["B"]),
                                         reducer=dict(type="last", params=[]))]))
    return {"uid": "bond35-" + key, "title": "Bond · " + title, "folderUID": FOLDER,
            "ruleGroup": GROUP, "condition": "B", "data": [a, b], "for": duration,
            "noDataState": "OK", "execErrState": "Error", "isPaused": False,
            "labels": {"service": "bond"}, "annotations": {"summary": summary},
            "notification_settings": {"receiver": CONTACT}}


def read_rules(api):
    return {r["uid"]: r for r in api(API + "/alert-rules")}


def validate(existing, desired):
    for key, spec in desired.items():
        old = existing.get(key)
        if old is None:
            continue
        target = (old.get("notification_settings") or {}).get("receiver")
        queries = {q["refId"]: q["model"] for q in old["data"]}
        if (old["folderUID"] != FOLDER or old["ruleGroup"] != spec["ruleGroup"] or target != CONTACT
                or old["condition"] != "B" or queries.get("A", {}).get("expr") != spec["data"][0]["model"]["expr"]
                or old.get("isPaused")):
            sys.exit(f"{key} 기존 설정이 다르거나 일시 중지 상태입니다. 덮어쓰지 않았습니다.")


def manage(api, install, kubernetes=False):
    points = [p for p in api(API + "/contact-points") if p.get("name") == CONTACT]
    if len(points) != 1 or points[0].get("type") != "discord" or points[0].get("disableResolveMessage"):
        sys.exit("Bond-Discord 연락처 한 개와 Discord 연동 및 복구 알림 설정을 확인하세요.")
    group = "bond-k8s-health" if kubernetes else GROUP
    specs = {}
    for row in K8S_RULES if kubernetes else RULES:
        spec = rule(*row)
        if kubernetes:
            spec.update(uid="bond37-" + row[0], ruleGroup=group)
        specs[spec["uid"]] = spec
    total = len(specs)
    current = read_rules(api)
    validate(current, specs)
    for spec in specs.values():
        expr = spec["data"][0]["model"]["expr"]
        rows = api("/api/datasources/proxy/uid/" + SOURCE + "/api/v1/query?" +
                   urlencode({"query": expr}))["data"]["result"]
        if kubernetes and not install and not rows:
            print(spec["title"], "· 지표 없음")
            continue
        if len(rows) != 1:
            sys.exit("수집 데이터 확인 필요 · " + spec["title"] + " · pipeline 실행 후 재시도하세요.")
        print(spec["title"], "· 조건 충족" if float(rows[0]["value"][1]) > 0 else "· 조건 미충족")
    if install:
        try:
            folder = api("/api/folders/" + FOLDER)
        except HTTPError as exc:
            exc.close()
            if exc.code != 404:
                raise
            folder = api("/api/folders", {"uid": FOLDER, "title": FOLDER_TITLE})
        if folder["title"] not in (FOLDER_TITLE, "Bond Operations 35"):
            sys.exit("동일한 UID의 폴더가 있습니다. 설정을 중단합니다.")
        for key, spec in specs.items():
            if key not in current:
                api(API + "/alert-rules", spec)
                print("등록", key)
        current = read_rules(api)
        validate(current, specs)
    count = len(current.keys() & specs.keys())
    print(f"Bond-Discord · 등록 규칙 {count}/{total}")
    if count != len(specs):
        command = "k8s-init" if kubernetes else "alerts-init"
        sys.exit(f"누락된 규칙이 있습니다. {command} 으로 추가하세요.")

    if not install:
        groups = api("/api/prometheus/grafana/api/v1/rules")["data"]["groups"]
        titles = {s["title"] for s in specs.values()}
        live = {r["name"]: r for g in groups if g.get("name") == group
                for r in g.get("rules", []) if r.get("name") in titles}
        for name, row in live.items():
            print(name, row.get("state", "-"), row.get("health", "-"))
        if len(live) != total or any(r.get("health") != "ok" for r in live.values()):
            sys.exit("규칙 평가 확인 필요 · 90초 뒤 재시도하거나 Grafana Alert rules를 확인하세요.")
        print(f"규칙 평가 {total}/{total} OK · Discord 수신은 채널에서 확인하세요.")


if __name__ == "__main__":
    try:
        mode = sys.argv[1:]
        if mode == ["discord-template"]:
            print(discord_template())
            sys.exit(0)
        if mode not in (["alerts-init"], ["alerts-check"], ["k8s-init"], ["k8s-check"]):
            sys.exit("alerts-init | alerts-check | k8s-init | k8s-check")
        manage(local_api(), mode[0].endswith("-init"), mode[0].startswith("k8s-"))
    except HTTPError as e:
        e.close()
        sys.exit(f"Grafana 요청 실패 HTTP {e.code} · 로그인, 권한, 규칙 설정을 확인하세요.")
    except (OSError, KeyError, TypeError, ValueError):
        sys.exit("Grafana 응답을 확인할 수 없습니다. grafana-check 를 실행하세요.")
