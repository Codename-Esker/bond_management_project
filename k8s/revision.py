"""ReplicaSet 소유권과 복원 의존성 점검. 실제 리소스 변경은 release.sh에서 수행합니다."""
import json
import sys

LAST = "kubectl.kubernetes.io/last-applied-configuration"


def revision_info(items, uid, revision, container):
    matches = [rs for rs in items
               if rs["metadata"].get("annotations", {}).get("deployment.kubernetes.io/revision") == revision
               and any(owner["kind"] == "Deployment" and owner["uid"] == uid
                       for owner in rs["metadata"].get("ownerReferences", []))]
    if len(matches) != 1:
        raise SystemExit("현재 Deployment에 속한 리비전을 하나로 확인할 수 없습니다.")
    spec = matches[0]["spec"]["template"]["spec"]
    configs = {v["configMap"]["name"] for v in spec.get("volumes", []) if "configMap" in v}
    for c in spec["containers"]:
        configs.update(e["configMapRef"]["name"] for e in c.get("envFrom", []) if "configMapRef" in e)
    image = next(c["image"] for c in spec["containers"] if c["name"] == container)
    if not image.startswith("bond-web:"):
        raise SystemExit("복원할 이미지 이름을 확인하세요.")
    return [image, *sorted(configs)]


def apply_baseline(deployment):
    # 실제 복원된 템플릿만 이전 선언에 반영합니다. status, 서버 메타데이터는 복사하지 않습니다.
    declaration = json.loads(deployment["metadata"]["annotations"][LAST])
    if declaration["metadata"]["name"] != deployment["metadata"]["name"]:
        raise SystemExit("기존 apply 대상이 다릅니다.")
    declaration["spec"]["template"] = deployment["spec"]["template"]
    return declaration


if __name__ == "__main__":
    data = json.load(sys.stdin)
    if sys.argv[1] == "baseline":
        print(json.dumps(apply_baseline(data)))
    else:
        print(*revision_info(data["items"], *sys.argv[1:]), sep="\n")
