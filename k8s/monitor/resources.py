"""STEP 36-7-4. Read-only snapshot for our single-node kind lab."""
import argparse
import json
import subprocess
import time

NODE = "bond-dev-control-plane"


def get(*args):
    cmd = ["kubectl", "--context=kind-bond-dev", "--request-timeout=12s", "get", *args]
    return json.loads(subprocess.check_output(cmd, timeout=20))


def usage(data):
    cpu = (data.get("cpu") or {}).get("usageNanoCores")
    mem = (data.get("memory") or {}).get("workingSetBytes")
    return (cpu / 1_000_000 if cpu is not None else None,
            mem / 1048576 if mem is not None else None)


def show(name, values, status=""):
    cpu, mem = ("-" if v is None else f"{v:.2f}" for v in values)
    print(f"{name:<44} {cpu:>10} {mem:>10}  {status}")


def report(pods, stats):
    if stats["node"]["nodeName"] != NODE:
        raise ValueError("노드 이름이 예상과 다릅니다")
    by_uid = {p["podRef"]["uid"]: p for p in stats.get("pods", [])
              if p["podRef"]["namespace"] == "bond"}
    node = usage(stats["node"])
    print(f"{'Node / Pod':<44} {'CPU(m)':>10} {'MiB':>10}  Ready / 재시작")
    show(NODE, node)
    active = [p for p in pods["items"] if p["status"]["phase"] not in ("Failed", "Succeeded")]
    measured = ready = 0
    for p in sorted(active, key=lambda p: p["metadata"]["name"]):
        meta, status = p["metadata"], p["status"]
        values = usage(by_uid.get(meta["uid"], {}))
        ok = any(c["type"] == "Ready" and c["status"] == "True"
                 for c in status.get("conditions", []))
        restarts = sum(c["restartCount"] for c in status.get("containerStatuses", []))
        show(meta["name"], values, f"{'OK' if ok else status['phase']+'(대기)'} / {restarts}")
        measured += None not in values
        ready += ok
    n = len(active)
    good = n > 0 and measured == ready == n and None not in node
    print(f"{'PASS' if good else '확인 필요'} · bond Pod 측정 {measured}/{n} · Ready {ready}/{n}")
    return good


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", action="store_true", help="15초 간격 반복")
    args = parser.parse_args()
    while True:
        print(time.strftime("%Y-%m-%d %H:%M:%S"))
        pods = get("pods", "-n", "bond", "-o", "json")
        stats = get("--raw", f"/api/v1/nodes/{NODE}/proxy/stats/summary")
        ok = report(pods, stats)
        if not args.watch:
            return 0 if ok else 1
        time.sleep(15)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("조회 종료")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        raise SystemExit(f"조회 실패 · {error}")
