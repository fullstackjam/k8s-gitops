"""Exercise make setup-ssh with a synthetic agent and a disposable pmxcfs link."""
import base64
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def public_key(byte):
    data = b"\0\0\0\x0bssh-ed25519\0\0\0 " + byte * 32
    fp = "SHA256:" + base64.b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
    return "ssh-ed25519 " + base64.b64encode(data).decode(), fp


class SetupSSH(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.env = dict(HOME=temp.name, PATH=temp.name, PVE_HOST="192.0.2.10")
        for cmd in ("make", "sh", "ssh-keygen"):
            (self.home / cmd).symlink_to(shutil.which(cmd))
        (self.home / "python3").symlink_to(sys.executable)
        self.key, self.fp = public_key(b"a")
        self.other, _ = public_key(b"b")
        self.env["AGENT_KEYS"] = self.key + " agent comment"
        self.file = self.home / "authorized_keys"
        self.file.write_text(self.other + " original")
        self.link = self.home / "root-key"
        self.link.symlink_to(self.file)
        self.log = self.home / "calls"
        self.fake("ssh-add", """
assert sys.argv[1:] == ["-L"]
assert os.environ["SSH_AUTH_SOCK"] == "/agent path/socket"
print(os.environ["AGENT_KEYS"])
""")
        self.fake("ssh", """
args = sys.argv[1:]
if args == ["-G", "root@192.0.2.10", "true"]:
    print("identityagent /agent path/socket")
    sys.exit()
home = Path.home().resolve()
assert args[:2] == ["-S", "none"] and "ControlMaster=no" in args
assert args[-2] == "root@192.0.2.10" and "ForwardAgent=no" in args
if "-i" in args:
    key = Path(args[args.index("-i") + 1]).read_bytes()
if args[-1] == "true":
    assert "StrictHostKeyChecking=yes" in args and "BatchMode=yes" in args
    assert "PreferredAuthentications=publickey" in args
    call = "verify"
    if os.getenv("REJECT_VERIFY"):
        sys.exit(255)
else:
    import shlex
    assert "StrictHostKeyChecking=ask" in args and "NumberOfPasswordPrompts=1" in args
    if os.getenv("CHANGED_HOST"):
        sys.exit(255)
    cmd = shlex.split(args[-1])
    assert cmd[:2] == ["python3", "-c"]
    code = cmd[2].replace("/root/.ssh/authorized_keys", str(home / "root-key"))
    code = code.replace("/etc/pve/priv/authorized_keys", str(home / "authorized_keys"))
    code = code.replace("/usr/bin/pveversion", str(home / "ssh"))
    code = code.replace("/etc/pve/corosync.conf", str(home / "cluster"))
    code = code.replace("os.getuid()", "0").replace("socket.gethostname()", "'pve'")
    exec(code, {})
    call = "install"
with (home / "calls").open("a") as log:
    print(call, file=log)
""")

    def fake(self, cmd, body):
        p = self.home / cmd
        p.write_text(f"#!{sys.executable}\nimport os, sys\nfrom pathlib import Path\n" + body)
        p.chmod(0o700)

    def invoke(self, success=True, **env):
        proc = subprocess.run(["make", "setup-ssh"], env={**self.env, **env}, cwd=ROOT,
                              text=True, capture_output=True)
        self.assertEqual(proc.returncode == 0, success, proc.stderr)
        self.assertNotIn(self.key, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def test_repeat_and_verify(self):
        self.assertIn(self.fp, self.invoke())
        self.invoke()
        self.assertTrue(self.link.is_symlink())
        self.assertEqual(self.file.read_text(), self.other + " original\n" + self.key + " k8s-gitops\n")
        self.assertEqual(self.log.read_text().splitlines(), ["install", "verify", "verify"] * 2)

    def test_no_guessing(self):
        self.invoke(False, AGENT_KEYS="")
        self.invoke(False, PVE_KEY_FINGERPRINT="unknown")
        keys = self.key + "\n" + self.other
        self.assertIn(self.fp, self.invoke(False, AGENT_KEYS=keys))
        self.assertFalse(self.log.exists())
        self.invoke(AGENT_KEYS=keys, PVE_KEY_FINGERPRINT=self.fp)
        self.assertIn(self.key, self.file.read_text())

    def test_reject_changed_host_and_cluster(self):
        self.invoke(False, CHANGED_HOST="1")
        (self.home / "cluster").touch()
        self.invoke(False)
        self.assertEqual(self.file.read_text(), self.other + " original")

    def test_restricted_key_is_not_duplicated(self):
        restricted = 'restrict ' + self.key + ' old\n'
        self.file.write_text(restricted)
        self.invoke(False, REJECT_VERIFY="1")
        self.assertEqual(self.file.read_text(), restricted)
