import base64
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import identity as ident


class Identity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        home = patch.object(ident.gitops, "HOME", self.home)
        home.start()
        self.addCleanup(home.stop)

    def test_first_boot_requires_matching_single_use_marker(self):
        with patch.object(ident, "lookup", return_value=None), patch.object(ident, "obj") as obj, \
                patch.object(ident, "kube") as kube, patch.object(ident, "save") as save:
            obj.return_value = {"data": {"uid": "other"}}
            with self.assertRaises(SystemExit):
                ident.admin_password("admin", "new", True)
            kube.assert_not_called()
            obj.side_effect = [{"data": {"uid": "new"}}, None]
            kube.side_effect = [b"", b'{"output":"generated"}']
            self.assertEqual(ident.admin_password("admin", "new", True), "generated")
            save.assert_called_once_with("admin", "idm_admin", "generated")
            with self.assertRaises(SystemExit):
                ident.admin_password("admin", "new", True)
            self.assertEqual(kube.call_count, 2)
            self.assertIn("delete", kube.call_args_list[0].args)
            self.assertIn("recover-account", kube.call_args_list[1].args)

    def test_existing_password_never_recovers(self):
        with patch.object(ident, "lookup", return_value="stored"), patch.object(ident, "kube") as kube:
            self.assertEqual(ident.admin_password("admin", "existing", True), "stored")
            kube.assert_not_called()

    def test_user_and_private_link(self):
        call = Mock(side_effect=[None, {"attrs": {}}, None, None, {"token": "private+link"}])
        ident.person(call, "onboard-user", "alex", "Alex Lee", "alex@example.org")
        self.assertEqual(call.call_args_list[2].args[1]["attrs"]["mail"], ["alex@example.org"])
        self.assertEqual(call.call_args_list[3].args, ("group/cloudlab_dex_users/_attr/member", ["alex"]))
        self.assertEqual(call.call_args.args, ("person/alex/_credential/_update_intent/900",))
        link, = self.home.iterdir()
        self.assertEqual(link.stat().st_mode & 0o777, 0o600)
        self.assertEqual(link.read_text().strip(), ident.ORIGIN + "/ui/reset?token=private%2Blink")

    def test_repeated_or_conflicting_user_never_grants_access(self):
        call = Mock(return_value={"attrs": {"displayname": ["Alex"], "mail": ["a@example.org"]}})
        ident.person(call, "onboard-user", "alex", "Alex", "a@example.org")
        with self.assertRaises(SystemExit):
            ident.person(call, "onboard-user", "alex", "Alex", "b@example.org")
        self.assertEqual([c.args for c in call.call_args_list], [("person/alex",)] * 2)
        self.assertFalse(list(self.home.iterdir()))

    def test_reset_only_issues_intent_for_regular_person(self):
        call = Mock(side_effect=[None, {"attrs": {}}, {"token": "test"}])
        for name in ("admin", "idm_admin", "../other", "unknown"):
            with self.assertRaises(SystemExit):
                ident.person(call, "reset-password", name, "", "")
        ident.person(call, "reset-password", "alex", "", "")
        self.assertEqual(call.call_count, 3)
        self.assertTrue(all(len(c.args) == 1 for c in call.call_args_list))

    def test_registration_retries_without_duplicate_writes(self):
        entries = {}
        writes = []
        def api(path, body=None):
            if body is None:
                return entries.get(path)
            writes.append(path)
            if path == "group":
                entries["group/" + ident.GROUP] = body
            elif path == "oauth2/_basic":
                entries["oauth2/dex"] = body
                entries["oauth2/dex/_basic_secret"] = "client"
            elif "_attr" in path:
                entries["oauth2/dex"]["attrs"]["oauth2_rs_origin"] = body
            else:
                entries["oauth2/dex"]["attrs"]["oauth2_rs_scope_map"] = [
                    ident.GROUP + "@test: " + json.dumps(body)]
        with patch.object(ident, "lookup", side_effect=[None, None, "client"]), patch.object(ident, "save") as save:
            for _ in range(2):
                self.assertEqual(ident.register(api, "dex"), "client")
            save.assert_called_once()
        self.assertEqual(len(writes), 4)
        self.assertFalse(any("member" in path for path in writes))
        entries["oauth2/dex"]["attrs"]["oauth2_rs_origin"] = ["https://wrong.example"]
        with self.assertRaises(SystemExit):
            ident.register(api, "dex")

    def test_rebuild_preserves_only_current_identity(self):
        script = Path("infrastructure/proxmox/rebuild/cluster.sh").read_text()
        block = script[script.index("clients=$(kube"):script.index("fi | kube apply") + 2]
        data = {"grafana": "new", "kanidm": "old", "enrollment": "old"}
        platform = {"items": [{"metadata": {"namespace": "identity-inputs", "name": "clients"}, "data": data}]}
        (self.home / "platform.json").write_text(json.dumps(platform))
        for existing in ("", '{"data":{"kanidm":"active","enrollment":"active","grafana":"prior"}}'):
            rendered = subprocess.run(["bash", "-ec", 'set -o pipefail; kube(){ printf %s "$prior"; }; ' + block],
                           env=dict(os.environ, seed=str(self.home), prior=existing), check=True, capture_output=True)
            result = json.loads(rendered.stdout)["items"][0]["data"]
            self.assertEqual(result["grafana"], "new")
            if existing:
                self.assertEqual(result["kanidm"], "active")
                self.assertEqual(result["enrollment"], "active")
            else:
                self.assertEqual(base64.b64decode(result["kanidm"]), b"unenrolled")
                self.assertTrue(json.loads(base64.b64decode(result["enrollment"]))["config"]["enablePasswordDB"])

    def test_enrollment_waits_for_projection_and_helm(self):
        encoded = base64.b64encode(b"client").decode()
        config = base64.b64encode(b'{"config":{"enablePasswordDB":false}}').decode()
        source = {"data": {"kanidm": "unenrolled", "enrollment": config}}
        target = {"data": {"KANIDM_CLIENT_SECRET": encoded, "enrollment.yaml": config}}
        def get(ns, kind, name):
            if kind == "helmrelease":
                return {"status": {"lastHandledReconcileAt": "42",
                                   "conditions": [{"type": "Ready", "status": "True"}]}}
            return source if ns == "identity-inputs" else target
        with patch.object(ident, "obj", get), patch.object(ident.time, "time_ns", return_value=42), \
                patch.object(ident, "kube") as kube:
            ident.enroll("client")
            first, refresh, reconcile = kube.call_args_list
            self.assertEqual(json.loads(first.kwargs["data"])["stringData"]["kanidm"], "client")
            self.assertIn("--patch-file=/dev/stdin", first.args)
            self.assertIn("force-sync=42", refresh.args)
            self.assertIn("reconcile.fluxcd.io/requestedAt=42", reconcile.args)
            source["data"]["kanidm"] = encoded
            kube.reset_mock()
            ident.enroll("client")
            self.assertFalse(any("patch" in c.args for c in kube.call_args_list))

    def test_make_commands_with_isolated_transports(self):
        import sys
        kubeconfig = self.home / "fixture"
        kubeconfig.touch()
        python = self.home / "python3"
        python.write_text(f"#!{sys.executable}\n" + """
import sys
from unittest.mock import Mock
sys.path.insert(0, 'scripts')
import identity as i
assert sys.argv[1] == 'scripts/identity.py'
i.obj = lambda *args: {'metadata': {'uid': 'fixture'}}
i.lookup = lambda title: 'fixture'
i.register = lambda call, title: 'fixture'
i.enroll = lambda token: print('enrolled')
def api(path, body=None):
    if path == 'person' and not body:
        return [{'attrs': {'name':['alex']}}]
    if path == 'person/alex':
        return None if sys.argv[2]=='onboard-user' else {'attrs': {'name':['alex']}}
    if '_update_intent' in path:
        return {'token':'private-test-value'}
    return {'attrs':{}}
i.Kanidm = lambda: Mock(call=api)
i.main(sys.argv[2])
""")
        python.chmod(0o700)
        env = {"K8S_GITOPS_HOME": str(self.home), "IDENTITY_KUBECONFIG": str(kubeconfig),
               "PATH": str(self.home) + os.pathsep + os.environ["PATH"]}
        for action, expected in [("list-users", "alex"), ("identity-init", "enrolled"),
                                 ("onboard-user", "Private setup link"), ("reset-password", "Private setup link")]:
            proc = subprocess.run(["make", action, "USERNAME=alex", "FULLNAME=Alex Lee", "EMAIL=a@example.org"],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn(expected, proc.stdout)
            self.assertNotIn("private-test-value", proc.stdout + proc.stderr)
