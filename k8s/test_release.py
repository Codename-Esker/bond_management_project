"""클러스터에 접속하지 않는 STEP 37 배포 회귀 검사. kubectl과 PyYAML 사용."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from unittest.mock import patch
import verify_image as vi
from revision import LAST, apply_baseline, revision_info


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = shutil.copytree(Path(__file__).parent, Path(tmp.name) / "k8s")

    def render(self, folder):
        data = subprocess.check_output(["kubectl", "kustomize", self.root / folder])
        resources = list(yaml.safe_load_all(data))
        maps = {r["metadata"]["name"]: r["data"] for r in resources if r["kind"] == "ConfigMap"}
        pod = next(r["spec"]["template"]["spec"] for r in resources if r["kind"] == "Deployment")
        return maps, pod

    def test_sidecar_never_receives_db_config(self):
        names = []
        for folder, filename, target in [("pg", "web/web.yaml", "web"), ("bridge", "bridge/worker.yaml", "worker")]:
            path = self.root / filename
            docs = list(yaml.safe_load_all(path.read_text()))
            docs[0]["spec"]["template"]["spec"]["containers"].insert(0, {"name": "sidecar", "image": "example"})
            path.write_text(yaml.safe_dump_all(docs))
            maps, pod = self.render(folder)
            containers = {c["name"]: c for c in pod["containers"]}
            self.assertNotIn("envFrom", containers["sidecar"])
            self.assertNotIn("env", containers["sidecar"])
            name = containers[target]["envFrom"][0]["configMapRef"]["name"]
            names.append(name)
            self.assertEqual(maps[name]["BOND_DB"], "postgres")
            self.assertNotIn("BOND_PG_PASSWORD", maps[name])
            env = {item["name"]: item for item in containers[target]["env"]}
            self.assertEqual(env["BOND_PG_PASSWORD"]["valueFrom"]["secretKeyRef"]["key"], "app")
            self.assertEqual(env["BOND_WORKER_ROLE"]["value"], "business")
        self.assertEqual(*names)

    def test_python_changes_update_only_the_mounted_config(self):
        for folder, file in [("queue", "queue_probe.py"), ("bridge", "bridge36.py")]:
            def mounted():
                maps, pod = self.render(folder)
                name = pod["volumes"][0]["configMap"]["name"]
                self.assertEqual(maps[name][file], (self.root / folder / file).read_text())
                return name

            before = mounted()
            self.assertEqual(mounted(), before)
            with (self.root / folder / file).open("a") as out:
                out.write("\n# test change\n")
            self.assertNotEqual(mounted(), before)

    def test_runtime_image(self):
        image = "bond-web:test"
        config = "sha256:" + "a"*64
        identity = (["sha256:" + "b"*64, config], ("linux", "amd64"))
        status = dict(name="worker", image="docker.io/library/" + image, ready=True,
                      state={"running": {}}, imageID="containerd://" + config)
        pod = {"metadata": {"name": "example"}, "spec": {"nodeName": vi.NODE, "containers": [{"name": "worker", "image": image}]},
               "status": {"containerStatuses": [status]}}
        vi.verify([pod], "worker", image, identity)
        with patch.object(vi, "chain", return_value=["other", config]):
            status["imageID"] = "sha256:" + "c"*64
            with self.assertRaises(SystemExit):
                vi.verify([pod], "worker", image, identity)
        status["imageID"] = config
        status["image"] = "bond-web:previous"
        with self.assertRaises(SystemExit):
            vi.verify([pod], "worker", image, identity)
        with self.assertRaises(SystemExit):
            vi.verify([], "worker", image, identity)

    def test_platform_and_stale_tag(self):
        root, index, manifest, config, other = ["sha256:" + x*64 for x in "abcde"]
        docs = {root: {"manifests": [{"digest": index}]},
                index: {"manifests": [{"digest": manifest, "platform": {"os": "linux", "architecture": "amd64"}},
                                      {"digest": other, "platform": {"os": "linux", "architecture": "arm64"}}]},
                manifest: {"config": {"digest": config}}}
        for key in (index, config, other):
            info = json.dumps([dict(Os="linux", Architecture="amd64", Id=key)])
            listing = "docker.io/library/bond-web:test index " + root
            with patch.object(vi, "read_descriptor", side_effect=docs.__getitem__), patch.object(
                    subprocess, "check_output", side_effect=[info, listing]):
                if key == other:
                    with self.assertRaises(SystemExit):
                        vi.identity("bond-web:test")
                else:
                    self.assertEqual(vi.identity("bond-web:test")[0], [root, index, manifest, config])

    def test_revision_owner_refs_and_apply(self):
        meta = {"annotations": {"deployment.kubernetes.io/revision": "3"},
                "ownerReferences": [{"kind": "Deployment", "uid": "current"}]}
        container = dict(name="worker", image="bond-web:old", envFrom=[{"configMapRef": {"name": "db"}}])
        spec = {"template": {"spec": {"containers": [container], "volumes": [{"configMap": {"name": "code"}}]}}}
        rs = [{"metadata": meta, "spec": spec}]
        self.assertEqual(revision_info(rs, "current", "3", "worker"), ["bond-web:old", "code", "db"])
        with self.assertRaises(SystemExit):
            revision_info(rs, "deleted", "3", "worker")
        previous = {"metadata": {"name": "app"}, "spec": {"replicas": 1, "template": {}}}
        live = {"metadata": {"name": "app", "annotations": {LAST: json.dumps(previous)}},
                "spec": spec, "status": {}}
        previous["spec"].update(spec)
        self.assertEqual(apply_baseline(live), previous)

    def test_web_redis(self):
        _, pod = self.render("pg")
        web = next(c for c in pod["containers"] if c["name"] == "web")
        env = {v["name"]: v.get("value") for v in web["env"]}
        self.assertEqual(env["BOND_IN_COMPOSE"], "1")
        self.assertEqual(env["BOND_REDIS"], "redis://bond-redis:6379/0")

    def test_dashboard_roles(self):
        panels = json.loads((self.root / "monitor/dashboard.json").read_text())["panels"]
        self.assertEqual({p["id"] for p in panels}, set(range(1, 21)))
        occupied = set()
        for panel in panels:
            g = panel["gridPos"]
            self.assertLessEqual(g["x"] + g["w"], 24)
            cells = {(x,y) for x in range(g["x"], g["x"]+g["w"]) for y in range(g["y"], g["y"]+g["h"])}
            self.assertFalse(cells & occupied)
            occupied.update(cells)
        self.assertEqual(panels[-1]["type"], "state-timeline")
        self.assertEqual(len(panels[-1]["targets"]), 2)
        queries = [t["expr"] for p in panels for t in p["targets"]]
        for role in ("business", "practice"):
            matches = [q for q in queries if f"k8s_bond_{role}_worker_recent_pong" in q]
            self.assertEqual(len(matches), 2)
            for query in matches:
                self.assertIn("vector(-1)", query)
                self.assertIn(f"k8s_bond_{role}_worker_legacy", query)


if __name__ == "__main__":
    unittest.main()
