import base64
import io
import json
from pathlib import Path
import os
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import yaml
from scripts import seed


class Deployment(unittest.TestCase):
    def test_dependency_graph(self):
        root = yaml.safe_load(Path("kubernetes/flux/bootstrap/cluster.yaml").read_text())
        self.assertEqual(root["spec"]["path"], "./kubernetes/flux/kustomizations")
        graph = {}
        for obj in yaml.safe_load_all(Path("kubernetes/flux/kustomizations/reconciliation.yaml").read_text()):
            spec = obj["spec"]
            self.assertRegex(spec["path"], r"^\./kubernetes/(flux/kustomizations|apps|system|platform|monitoring)/[a-z0-9-]+$")
            self.assertTrue((Path(spec["path"]) / "kustomization.yaml").is_file())
            graph[obj["metadata"]["name"]] = {d["name"] for d in spec.get("dependsOn", [])}
        self.assertIn("proxmox-bindings", graph["proxmox-identity"])
        self.assertIn("proxmox-controllers", graph["proxmox-bindings"])
        done = set()
        while graph:
            batch = {k for k, v in graph.items() if v <= done}
            self.assertTrue(batch, f"Cyclic or missing dependency: {graph}")
            done.update(batch)
            for k in batch:
                del graph[k]

    def test_cold_start_waits_for_data_and_fails_closed(self):
        path = Path("kubernetes/flux/kustomizations/reconciliation.yaml")
        data = next(d["spec"] for d in yaml.safe_load_all(path.read_text())
                    if d["metadata"]["name"] == "proxmox-cloudlab-data")
        self.assertTrue(data["wait"])
        self.assertEqual(data["timeout"], "45m")
        script = Path("infrastructure/proxmox/rebuild/cluster.sh").read_text()
        loop = script[script.index("for component in"):].split("\ndone", 1)[0] + "\ndone"
        fixture = """
kube() {
    echo "$*"
    [[ "$*" != *"condition=Ready kustomization/proxmox-cloudlab-data"* ]]
}
die() { exit 42; }
"""
        result = subprocess.run(["bash", "-eu", "-c", fixture + loop], capture_output=True, text=True)
        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertIn("proxmox-cloudlab-data --timeout=55m", result.stdout)
        self.assertIn("status.phase=Pending", result.stderr)
        self.assertNotIn("proxmox-controllers", result.stdout)

    def test_each_service_has_one_flux_owner(self):
        base = Path("kubernetes")
        groups = base / "flux/kustomizations"
        expected = [service.resolve()
                    for layer in ("system", "platform", "monitoring", "apps")
                    for service in (base / layer).iterdir() if service.is_dir()]
        owned = []
        for item in yaml.safe_load_all((groups / "reconciliation.yaml").read_text()):
            folder = Path(item["spec"]["path"])
            if folder.parent == groups:
                resources = yaml.safe_load((folder / "kustomization.yaml").read_text())["resources"]
                owned.extend((folder / resource).resolve() for resource in resources)
            else:
                owned.append(folder.resolve())
        self.assertCountEqual(expected, owned)
        for folder in expected:
            self.assertTrue((folder / "kustomization.yaml").is_file(), str(folder))

    def test_local_only(self):
        for group in ("apps/excalidraw", "apps/speedtest", "platform/ntfy", "platform/dex", "platform/kanidm"):
            folder = Path("kubernetes", group)
            resources = yaml.safe_load((folder / "kustomization.yaml").read_text())["resources"]
            self.assertTrue(resources)
            for filename in resources:
                path = folder / filename
                for obj in yaml.safe_load_all(path.read_text()):
                    if obj["kind"] == "HTTPRoute":
                        parent = obj["spec"]["parentRefs"][0]
                        self.assertEqual((parent["name"], parent["sectionName"]), ("lab-secure", "websecure"))
        dns = list(yaml.safe_load_all(Path("kubernetes/system/external-dns/external-dns.yaml").read_text()))[1]
        values = dns["spec"]["values"]
        self.assertEqual(values["domainFilters"], ["apps.fullstackjam.com"])
        self.assertEqual(values["policy"], "upsert-only")
        self.assertEqual(values["labelFilter"], "cloudlab.fullstackjam.com/publish=true")

    def test_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = tmp + "/age"
            subprocess.run(["age-keygen", "-o", key], stderr=subprocess.DEVNULL, check=True)
            pub = seed.run("age-keygen", "-y", key).decode().strip()
            config = {"receivers": [{"name": "old"}], "route": {"receiver": "old", "routes": [
                {"receiver": "old", "matchers": ['team="ops"']}]}}
            data = base64.b64encode(json.dumps(config).encode()).decode()
            items = [{"metadata": {"name": "cloudlab-alertmanager"}, "data": {"alertmanager.yaml": data}}]
            archive = io.BytesIO()
            with tarfile.open(fileobj=archive, mode="w:gz") as tar:
                for name in ("secrets.json", "backup.env", "kuma-users.json", "ssh.pub"):
                    payload = json.dumps(items).encode() if name == "secrets.json" else b"fixture"
                    entry = tarfile.TarInfo("cloudlab-seed/" + name)
                    entry.size = len(payload)
                    tar.addfile(entry, io.BytesIO(payload))
            env = dict(SOPS_AGE_KEY_FILE=key, AGE_RECIPIENT=pub, SETTINGS=tmp + "/settings.json", SEED=tmp + "/seed.age")
            Path(env["SEED"]).write_bytes(seed.run("age", "-r", pub, data=archive.getvalue()))
            original = seed.run

            def fake(*args, **kw):
                if args[0] == "terraform":
                    return b'{"cert-manager":"cert-only","external-dns":"dns-only"}'
                return original(*args, **kw)

            with patch.dict(os.environ, env), patch.object(seed, "run", fake):
                files = seed.bundle()
                self.assertEqual(files, seed.bundle())
                private = seed.encrypted_settings()
                self.assertNotIn(private["publisher"], Path(env["SETTINGS"]).read_text())
                with self.assertRaises(ValueError):
                    seed.platform(private, {"cert-manager": "", "external-dns": "test"})
                private["kanidm"] = "fixture"
                enrolled = seed.platform(private, {"cert-manager": "test", "external-dns": "test"})
                self.assertFalse(json.loads(base64.b64decode(enrolled["items"][2]["data"]["enrollment"]))["config"]["enablePasswordDB"])
            objects = json.loads(files["platform.json"])["items"]
            self.assertEqual(len(objects), 4)
            self.assertNotEqual(objects[0]["data"], objects[1]["data"])
            self.assertEqual(json.loads(base64.b64decode(objects[2]["data"]["enrollment"]))["config"]["connectors"], [])
            rendered = json.loads(files["secrets.json"])
            seed.notifications(rendered, private)
            result = yaml.safe_load(base64.b64decode(rendered[0]["data"]["alertmanager.yaml"]))
            self.assertEqual(result["route"]["routes"][1], config["route"])
            self.assertEqual(len(result["receivers"]), 2)
            self.assertTrue(result["route"]["routes"][0]["continue"])
