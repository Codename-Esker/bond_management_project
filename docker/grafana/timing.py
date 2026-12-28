"""STEP 35 전용 Grafana 규칙 그룹의 시간 설정만 조정한다."""
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from copy import deepcopy
from alerts import API, FOLDER, GROUP, RULES, local_api, rule, validate

ROUTE = f"{API}/folder/{FOLDER}/rule-groups/{GROUP}"
BACKUP = Path.home() / ".config/bond-step29/before-fast-35.json"
SPECS = {r["uid"]: r for r in (rule(*row) for row in RULES)}
TIMERS = {"group_wait": "10s", "group_interval": "30s"}


def read(api):
    group = api(ROUTE)
    rows = {r["uid"]: r for r in group["rules"]}
    if (group.get("title", group.get("name")) != GROUP or group.get("folderUid", FOLDER) != FOLDER
            or len(group["rules"]) != 5 or rows.keys() != SPECS.keys()):
        sys.exit("전용 그룹의 규칙 5개가 일치하지 않아 중단했습니다.")
    validate(rows, SPECS)
    return group


def settings(group):
    rows = {}
    for r in group["rules"]:
        n = r["notification_settings"]
        rows[r["uid"]] = {"for": r["for"], **{k: n[k] for k in TIMERS if n.get(k)}}
    return {"interval": group["interval"], "rows": rows}


def show(values):
    print("규칙 평가 주기", values["interval"], "초")
    for key, row in values["rows"].items():
        print(SPECS[key]["title"], "· 조건 유지", row["for"], "· 최초 대기",
              row.get("group_wait", "기본값"), "· 변경 간격", row.get("group_interval", "기본값"))


def desired(values):
    result = deepcopy(values)
    result["interval"] = 10
    for uid, row in result["rows"].items():
        row.update(TIMERS)
        if uid == "bond35-worker":
            row["for"] = "20s"
    return result


def update(group, target):
    data = deepcopy(group)
    data["interval"] = target["interval"]
    for r in data["rules"]:
        config = target["rows"][r["uid"]]
        r["for"] = config["for"]
        n = r["notification_settings"]
        for k in TIMERS:
            n.pop(k, None)
            if k in config:
                n[k] = config[k]
    return data


def run(api, command, path=BACKUP):
    group = read(api)
    old = settings(group)
    show(old)
    if command == "alerts-timing":
        return
    if command == "alerts-fast":
        target = desired(old)
    elif command == "alerts-restore" and path.is_file():
        target = json.loads(path.read_text())
        if target["rows"].keys() != SPECS.keys():
            sys.exit("백업 규칙 목록을 확인하세요.")
    else:
        sys.exit("명령 또는 시간 설정 백업을 확인하세요.")
    if old == target:
        print("이미 적용된 설정입니다.")
        return
    if command == "alerts-fast":
        if path.exists():
            if json.loads(path.read_text()) != old:
                sys.exit("기존 백업과 현재 설정이 다릅니다. 백업을 보존하고 중단했습니다.")
        else:
            with path.open("x") as out:
                json.dump(old, out, indent=2)
            print("변경 전 시간 설정 보관", path)
    live = api("/api/prometheus/grafana/api/v1/rules")["data"]["groups"]
    titles = {r["title"] for r in group["rules"]}
    states = [r for g in live if g.get("name") == GROUP for r in g.get("rules", [])
              if r.get("name") in titles]
    if len(states) != 5 or any(r.get("state") != "inactive" or r.get("health") != "ok" for r in states):
        sys.exit("모든 규칙이 inactive ok 상태일 때 적용하세요.")
    if read(api) != group:
        sys.exit("점검 중 설정이 변경되었습니다. 다시 확인하세요.")
    api(ROUTE, update(group, target), method="PUT")
    result = settings(read(api))
    print("저장 후 재조회")
    show(result)
    if result != target:
        sys.exit("저장된 시간 설정이 예상값과 다릅니다. alerts-timing 결과를 확인하세요.")
    print("시간 설정 5/5 확인 완료")


if __name__ == "__main__":
    try:
        run(local_api(), sys.argv[1])
    except HTTPError as err:
        err.close()
        sys.exit(f"Grafana HTTP {err.code} · alerts-timing 으로 설정을 확인하세요.")
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("Grafana 연결, 설정 형식 또는 백업 파일을 확인하세요.")
