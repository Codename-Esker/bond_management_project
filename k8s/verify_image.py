"""종료 중인 Pod를 제외하고 실행 중인 모든 대상 컨테이너를 확인합니다."""
import json
import sys


def verify(pods, container, expected):
    active = [p for p in pods if not p["metadata"].get("deletionTimestamp")]
    if not active:
        raise SystemExit("실행 중인 Pod가 없습니다.")
    for pod in active:
        name = pod["metadata"]["name"]
        spec = next(c for c in pod["spec"]["containers"] if c["name"] == container)
        status = next((c for c in pod["status"].get("containerStatuses", []) if c["name"] == container), {})
        actual = status.get("image", "").removeprefix("docker.io/library/")
        if (spec["image"] != expected or actual != expected or not status.get("ready")
                or "running" not in status.get("state", {}) or not status.get("imageID")):
            raise SystemExit(f"{name} 실행 이미지 또는 준비 상태 불일치 · {actual} / {expected}")
        print(name, actual, status["imageID"])


if __name__ == "__main__":
    verify(json.load(sys.stdin)["items"], *sys.argv[1:])
