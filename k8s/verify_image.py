"""Docker → 단일 kind 노드 → 실행 Pod의 이미지 참조를 대조합니다."""
import json
import re
import subprocess
import sys

NODE = "bond-dev-control-plane"
CTR = ["docker", "exec", NODE, "ctr", "-n", "k8s.io"]


def digest(value):
    match = re.fullmatch(r"(?:[^@]+@|[a-z0-9-]+://)?(sha256:[0-9a-f]{64})", value)
    if not match:
        raise SystemExit("잘못된 이미지 식별자")
    return match[1]


def read_descriptor(key):
    return json.loads(subprocess.check_output([*CTR, "content", "get", digest(key)]))


def chain(root, platform):
    """가져오기용 색인 → 플랫폼 색인 → 매니페스트 → 구성 ID 순으로 좁힙니다."""
    ids = [digest(root)]
    for _ in range(5):
        doc = read_descriptor(ids[-1])
        if "config" in doc:
            return ids + [digest(doc["config"]["digest"])]
        choices = []
        for entry in doc.get("manifests", []):
            target = entry.get("platform")
            if not target or (target["os"], target["architecture"]) == platform:
                choices.append(entry)
        if len(choices) != 1:
            raise SystemExit("플랫폼별 이미지 참조를 하나로 확정할 수 없습니다.")
        ids.append(digest(choices[0]["digest"]))
    raise SystemExit("이미지 색인 중첩 한도 초과")


def identity(image):
    info = json.loads(subprocess.check_output(["docker", "image", "inspect", image]))[0]
    platform = (info["Os"], info["Architecture"])
    listing = subprocess.check_output([*CTR, "images", "ls"], text=True)
    for line in listing.splitlines():
        fields = line.split()
        if fields and fields[0].removeprefix("docker.io/library/") == image:
            ids = chain(fields[2], platform)
            if digest(info["Id"]) not in ids:
                raise SystemExit(f"{image} 동일 태그의 다른 이미지가 노드에 있습니다. 덮어쓰지 않았습니다.")
            return ids, platform
    return None


def verify(pods, container, expected, identity_info):
    ids, platform = identity_info
    active = [p for p in pods if not p["metadata"].get("deletionTimestamp")]
    if not active:
        raise SystemExit("실행 중인 Pod가 없습니다.")
    for pod in active:
        name = pod["metadata"]["name"]
        spec = next((c for c in pod["spec"]["containers"] if c["name"] == container), {})
        status = next((c for c in pod["status"].get("containerStatuses", []) if c["name"] == container), {})
        actual = status.get("image", "").removeprefix("docker.io/library/")
        if (pod["spec"].get("nodeName") != NODE or spec.get("image") != expected or actual != expected
                or not status.get("ready") or "running" not in status.get("state", {}) or not status.get("imageID")):
            raise SystemExit(f"{name} 실행 이미지 또는 준비 상태 불일치 · {actual} / {expected}")
        running = digest(status["imageID"])
        if running not in ids:
            # kind가 덧붙인 외부 색인도 동일한 매니페스트와 구성을 가리켜야 합니다.
            if chain(running, platform)[-2:] != ids[-2:]:
                raise SystemExit(f"{name} 실행 이미지 digest 불일치")
        print(name, actual, status["imageID"])


if __name__ == "__main__":
    mode, image = sys.argv[1:3]
    info = identity(image)
    if mode == "load" and not info:
        subprocess.run(["kind", "load", "docker-image", image, "--name", "bond-dev"], check=True)
        info = identity(image)
    if not info:
        raise SystemExit(f"노드 이미지 누락 · {image}")
    print(image, "구성 ID", info[0][-1])
    if mode == "pods":
        verify(json.load(sys.stdin)["items"], sys.argv[3], image, info)
