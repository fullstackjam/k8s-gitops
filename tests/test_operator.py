"""Run the public Make targets with an isolated PATH and synthetic identities."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Operator(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.log = self.home / "calls"
        self.env = dict(PATH=str(self.home), HOME=str(self.home), K8S_GITOPS_HOME=str(self.home),
                        KUBECONFIG="forbidden", LOG=str(self.log))
        # Nix wraps Python to expose its packages. Preserve just those import
        # paths when the fixture launches the unwrapped sys.executable.
        self.env["PYTHONPATH"] = os.pathsep.join(
            path for path in sys.path if Path(path).name in {"site-packages", "dist-packages"}
        )
        for name in ("age", "age-keygen", "sops", "make", "sh"):
            (self.home / name).symlink_to(shutil.which(name))
        (self.home / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        (self.home / "python3").chmod(0o700)
        template = (ROOT / "infrastructure/ansible/refs.env.example").read_text()
        (self.home / "refs.env").write_text(template.replace("op://VAULT/", "op://fixture/"))
        self.fake("op", """import os,sys
assert sys.argv[1:3] == ['run','--']
for k, v in os.environ.copy().items():
    if v.startswith('op://'):
        os.environ[k] = os.environ['FIXTURE'] if k == 'AGE_IDENTITY' else 'mock'
os.execv(sys.argv[3],sys.argv[3:])
""")
        for name in ("ssh", "kubectl", "terraform", "ansible-playbook", "git"):
            self.fake(name, """import os,sys
args=' '.join(sys.argv[1:])
with open(os.environ['LOG'],'a') as output:
    print(os.path.basename(sys.argv[0]), args, os.environ.get('ACTIVATE'), file=output)
if 'jsonpath=' in args: print('https://127.0.0.1:16444',end='')
if 'rev-parse' in args or 'ls-remote' in args: print('abc')
""")

    def fake(self, name, body):
        file = self.home / name
        file.write_text("#!" + sys.executable + "\n" + body)
        file.chmod(0o700)

    def invoke(self, target, success=True):
        proc = subprocess.run(["make", target], cwd=ROOT, env=self.env, text=True, capture_output=True)
        self.assertEqual(proc.returncode == 0, success, proc.stderr)
        return proc.stdout

    def test_config_home_compatibility(self):
        self.env.pop("K8S_GITOPS_HOME")
        current = self.home / ".config/k8s-gitops"
        legacy = self.home / ".config/cloudlab"
        self.assertEqual(self.invoke("config-home").strip(), str(current.resolve()))
        legacy.mkdir(parents=True)
        self.assertEqual(self.invoke("config-home").strip(), str(legacy.resolve()))
        current.mkdir()
        self.assertEqual(self.invoke("config-home").strip(), str(current.resolve()))
        self.env["CLOUDLAB_HOME"] = str(legacy)
        self.assertEqual(self.invoke("config-home").strip(), str(legacy.resolve()))
        self.env["K8S_GITOPS_HOME"] = str(self.home)
        self.assertEqual(self.invoke("config-home").strip(), str(self.home.resolve()))

    def test_plan_matches_existing_reservations(self):
        self.invoke("router", False)
        data = subprocess.check_output(
            ["bash", "infrastructure/proxmox/rebuild/up.sh", "--plan"], cwd=ROOT, text=True)
        guide = (ROOT / "docs/network.md").read_text()
        for i in range(3):
            mac = f"02:29:23:30:00:0{i}"
            self.assertRegex(data, f"talos-10{i} .*{mac} DHCP")
            self.assertIn(f"| talos-10{i} | {mac} | 192.168.2.10{i} |", guide)
        self.assertNotIn("host-record=", data)
        self.assertNotIn("lab.fullstackjam.com", data)
        self.assertFalse(self.log.exists())

    def test_gate(self):
        self.invoke("activate", False)
        self.assertFalse(self.log.exists())

    def test_plan(self):
        self.invoke("plan")
        calls = self.log.read_text()
        self.assertIn("terraform -chdir=infrastructure/terraform/cloudflare init", calls)
        self.assertIn("terraform -chdir=infrastructure/terraform/cloudflare plan", calls)
        self.assertNotIn("apply", calls)
        self.assertNotIn("ssh", calls)

    def test_fail_closed(self):
        (self.home / "refs.env").write_text("STATE_BUCKET=plaintext")
        self.invoke("up", False)
        self.assertFalse(self.log.exists())

    def test_kubeconfig(self):
        self.invoke("kubeconfig")
        calls = self.log.read_text()
        self.assertIn("ExitOnForwardFailure=yes", calls)
        self.assertIn("get nodes talos-100 talos-101 talos-102", calls)
        self.assertNotIn("forbidden", calls)
        self.assertEqual((self.home / "talos.yaml").stat().st_mode & 0o777, 0o600)

    def prepare_seed(self):
        import io
        import tarfile
        for name in ("cut", "env", "uname"):
            (self.home / name).symlink_to(shutil.which(name))
        key = subprocess.check_output(["age-keygen"], stderr=subprocess.DEVNULL)
        self.env.update(FIXTURE=key.decode(), ACTIVATE="1")
        pub = subprocess.check_output(["age-keygen", "-y"], input=key).decode().strip()
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w:gz") as tar:
            for name in ("backup.env", "ssh.pub", "kuma-users.json", "secrets.json"):
                tar.addfile(tarfile.TarInfo("cloudlab-seed/" + name))
        (self.home / "recovery-seed.age").write_bytes(
            subprocess.check_output(["age", "-r", pub], input=data.getvalue()))

    def test_up_with_op_and_no_activation(self):
        self.prepare_seed()
        self.invoke("up")
        calls = self.log.read_text()
        self.assertLess(calls.index("--tags guard"), calls.index("terraform -chdir=infrastructure/terraform/cloudflare apply"))
        self.assertIn("ansible-playbook -i 192.168.2.10, infrastructure/ansible/site.yml 0", calls)
        self.assertFalse(list(self.home.glob("*/key")))
        self.assertTrue((self.home / "platform.sops.json").is_file())

    def test_backup_checks_snapshot_before_replacing_archive(self):
        from unittest.mock import patch
        from scripts import gitops
        key = subprocess.check_output(["age-keygen"], stderr=subprocess.DEVNULL)
        pub = subprocess.check_output(["age-keygen", "-y"], input=key).decode().strip()
        destination = self.home / "recovery-seed.age"
        destination.write_bytes(b"previous")
        values = dict.fromkeys(gitops.SOURCE, "mock")
        original = gitops.run

        def simulate(*args, **kwargs):
            if args[:2] != tuple(gitops.RECOVERY):
                return original(*args, **kwargs)
            if args[2] == "export":
                from infrastructure.proxmox.rebuild.recovery import backup_env
                parsed = backup_env(args[args.index("--backup-env") + 1])
                for key in gitops.RESTIC:
                    self.assertEqual(parsed[key], values[key])
                args[-1].mkdir()
                for name in ("backup.env", "ssh.pub", "kuma-users.json", "secrets.json"):
                    (args[-1] / name).write_text("mock")
            elif not valid:
                raise ValueError("snapshot failed")
            else:
                (args[-2] / "snapshot-id").write_text("a" * 64)

        with patch.object(gitops, "HOME", self.home), patch.object(gitops, "run", simulate):
            for valid in (False, True):
                with tempfile.TemporaryDirectory() as tmp:
                    (Path(tmp) / "key").write_bytes(key)
                    if valid:
                        gitops.backup(Path(tmp), values, pub)
                        self.assertNotEqual(destination.read_bytes(), b"previous")
                        from scripts.seed import read_archive
                        with patch.dict(os.environ, SEED=str(destination), SOPS_AGE_KEY_FILE=str(Path(tmp) / "key")):
                            self.assertEqual(read_archive()["snapshot-id"], b"a" * 64)
                    else:
                        with self.assertRaises(ValueError):
                            gitops.backup(Path(tmp), values, pub)
                        self.assertEqual(destination.read_bytes(), b"previous")

    def test_activate_checks_both_sides(self):
        self.prepare_seed()
        self.env.update(OLD_OFFLINE="1")
        for name in ("bash", "grep"):
            (self.home / name).symlink_to(shutil.which(name))
        self.fake("yq", "print('proxmox-cloudlab-public')")
        self.fake("jq", "import sys; sys.stdin.read()")
        self.fake("curl", """import os,sys
assert '--noproxy' in sys.argv and '*' in sys.argv
assert '-k' not in sys.argv and '--insecure' not in sys.argv
with open(os.environ['LOG'], 'a') as output:
    print('curl', *sys.argv[1:], file=output)
print('{}')
""")
        self.invoke("activate")
        calls = self.log.read_text()
        self.assertLess(calls.index("get nodes talos-100"), calls.index("--tags guard"))
        self.assertIn("ansible-playbook -i 192.168.2.10, infrastructure/ansible/site.yml 1", calls)
        self.assertIn("kustomization/proxmox-cloudlab-public", calls)
        for service in ("draw", "speedtest", "ntfy", "dex", "auth"):
            target = "30444:192.168.2.100" if service == "auth" else "443:192.168.2.200"
            self.assertIn(f"--resolve {service}.lab.fullstackjam.com:{target}", calls)
        self.assertIn("systemctl is-active cloudlab-backup.timer", calls)
        self.assertNotIn("terraform -chdir=infrastructure/terraform/cloudflare apply", calls)

    def test_doctor_requires_tools_but_no_private_dns(self):
        from unittest.mock import patch
        from scripts import gitops
        with patch("socket.gethostbyname", side_effect=AssertionError("Unexpected DNS lookup")), \
                patch.object(gitops.shutil, "which") as which, patch.object(gitops, "run") as command:
            which.return_value = None
            with self.assertRaisesRegex(SystemExit, "Missing age"):
                gitops.doctor()
            command.assert_not_called()
            which.return_value = "/fixture"
            gitops.doctor()
            command.assert_called_once()
            self.assertIn(gitops.TARGET, command.call_args.args)

    def test_reference_inventory_is_offline_and_redacted(self):
        (self.home / "refs.env").write_text("AGE_IDENTITY=op://fixture/secret/private\n")
        report = self.invoke("credentials")
        self.assertIn("backup missing SOURCE_CONFIG", report)
        self.assertNotIn("op://", report)
        self.assertFalse(self.log.exists())

    def test_reject_shared_state_key(self):
        refs = self.home / "refs.env"
        refs.write_text(refs.read_text().replace("ITEM/state-id", "COSITEM/access-key-id"))
        self.invoke("plan", False)
        self.assertFalse(self.log.exists())

    def test_rebuild_does_not_require_cloudflare_or_source(self):
        from scripts.gitops import STATE, PLATFORM
        self.prepare_seed()
        refs = self.home / "refs.env"
        refs.write_text("".join(line for line in refs.read_text().splitlines(True)
                                if line.partition("=")[0] in STATE + PLATFORM))
        self.invoke("rebuild")
        calls = self.log.read_text()
        self.assertNotIn("terraform -chdir=infrastructure/terraform/cloudflare apply", calls)
        self.assertIn("ansible-playbook -i 192.168.2.10, infrastructure/ansible/site.yml 0", calls)

    def test_rehearsal_only_requests_age(self):
        from scripts.gitops import GROUPS
        self.assertEqual(GROUPS["check-backup"], ["AGE_IDENTITY"])
        self.assertNotIn("TF_VAR_token_provisioner", GROUPS["rebuild"])
        self.assertNotIn("TF_VAR_token_provisioner", GROUPS["activate"])
        self.assertIn("TF_VAR_token_provisioner", GROUPS["plan"])
        self.assertIn("TF_VAR_token_provisioner", GROUPS["up"])
