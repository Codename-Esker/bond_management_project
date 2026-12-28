"""클러스터에 접속하지 않는 STEP 37 배포 회귀 검사. kubectl과 PyYAML 사용."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from verify_image import verify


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
        status = dict(name="worker", image="docker.io/library/" + image, ready=True,
                      state={"running": {}}, imageID="sha256:123")
        pod = {"metadata": {"name": "example"}, "spec": {"containers": [{"name": "worker", "image": image}]},
               "status": {"containerStatuses": [status]}}
        verify([pod], "worker", image)
        status["image"] = "bond-web:previous"
        with self.assertRaises(SystemExit):
            verify([pod], "worker", image)
        with self.assertRaises(SystemExit):
            verify([], "worker", image)

    def test_dashboard_roles(self):
        panels = json.loads((self.root / "monitor/dashboard.json").read_text())["panels"]
        self.assertEqual(len({p["id"] for p in panels}), 19)
        queries = [t["expr"] for p in panels for t in p["targets"]]
        for role in ("business", "practice"):
            self.assertIn(f'k8s_bond_{role}_worker_recent_pong{{job="k8s-pipeline"}}', queries)


if __name__ == "__main__":
    unittest.main()
