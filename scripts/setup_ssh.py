"""Authorize one agent key on a standalone PVE host via interactive OpenSSH."""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile


# PVE links root's authorized_keys into pmxcfs. Never replace the link or
# remove existing entries, including keys constrained by OpenSSH options.
INSTALL = r"""
import os
from pathlib import Path
import socket
import sys

if (os.getuid() != 0 or socket.gethostname().split('.')[0] != 'pve'
        or not Path('/usr/bin/pveversion').exists() or Path('/etc/pve/corosync.conf').exists()):
    sys.exit('Expected root on standalone pve')
path = Path('/root/.ssh/authorized_keys')
if path.resolve() != Path('/etc/pve/priv/authorized_keys') or not path.is_file():
    sys.exit('Unexpected PVE authorized_keys layout')
key = sys.stdin.buffer.read().strip()
kind, blob = key.split()
existing = path.read_bytes()
for line in existing.splitlines():
    if blob in line.split():
        break
else:
    with path.open('r+b') as output:
        output.seek(0, os.SEEK_END)
        if existing and not existing.endswith(b'\n'):
            output.write(b'\n')
        output.write(key + b' k8s-gitops\n')
"""


def agent_key(target):
    config = subprocess.check_output(["ssh", "-G", target, "true"], text=True)
    agent = next((line.split(" ", 1)[1] for line in config.splitlines()
                  if line.startswith("identityagent ")), "SSH_AUTH_SOCK")
    env = os.environ.copy()
    if agent != "SSH_AUTH_SOCK":
        env["SSH_AUTH_SOCK"] = os.path.expandvars(os.path.expanduser(agent))
    result = subprocess.run(["ssh-add", "-L"], env=env, capture_output=True)
    if result.returncode or not result.stdout.strip():
        raise SystemExit("Unlock 1Password and enable its SSH agent for this host.")
    keys = {}
    for line in result.stdout.splitlines():
        kind, blob, *_ = line.split()
        if kind not in (b"ssh-ed25519", b"ssh-rsa", b"ecdsa-sha2-nistp256"):
            continue
        key = kind + b" " + blob + b"\n"
        fingerprint = subprocess.check_output(
            ["ssh-keygen", "-E", "sha256", "-lf", "-"], input=key
        ).decode().split()[1]
        keys[fingerprint] = key
    if not keys:
        raise SystemExit("No supported SSH public key in the agent.")
    selected = os.environ.get("PVE_KEY_FINGERPRINT")
    if not selected and len(keys) == 1:
        selected = next(iter(keys))
    if selected not in keys:
        raise SystemExit("Select one key with PVE_KEY_FINGERPRINT=SHA256:...\n" + "\n".join(keys))
    print(f"Operator key for {target} is {selected}", flush=True)
    return keys[selected]


def setup(target):
    try:
        authorize(target)
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"{error.cmd[0]} failed. Check host trust, agent access and the PVE console.") from None


def authorize(target):
    key = agent_key(target)
    with tempfile.TemporaryDirectory() as tmp:
        public = Path(tmp) / "operator.pub"
        public.write_bytes(key)
        ssh = ["ssh", "-S", "none", "-o", "ControlMaster=no", "-o", "ForwardAgent=no",
               "-T", "-o", "IdentitiesOnly=yes", "-i", str(public), "-o", "HostKeyAlgorithms=ssh-ed25519"]
        print("Compare the host fingerprint with the PVE console before accepting.", flush=True)
        subprocess.run([*ssh, "-o", "StrictHostKeyChecking=ask", "-o", "BatchMode=no",
                        "-o", "PreferredAuthentications=publickey,password",
                        "-o", "NumberOfPasswordPrompts=1", target,
                        "python3 -c " + shlex.quote(INSTALL)], input=key, check=True)
        subprocess.run([*ssh, "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes",
                        "-o", "PreferredAuthentications=publickey", target, "true"], check=True)
    # Check the ordinary operator path too, without the temporary identity file.
    subprocess.run(["ssh", "-S", "none", "-o", "ControlMaster=no", "-o", "ForwardAgent=no",
                    "-o", "StrictHostKeyChecking=yes", "-o", "BatchMode=yes",
                    "-o", "PreferredAuthentications=publickey", target, "true"], check=True)
    print("Verified a fresh public-key login to", target)
