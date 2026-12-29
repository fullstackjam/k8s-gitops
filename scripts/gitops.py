"""Workstation entry points. Never use the ambient Kubernetes context."""
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile

def config_home():
    override = os.environ.get("K8S_GITOPS_HOME") or os.environ.get("CLOUDLAB_HOME")
    if override:
        return Path(override).expanduser().resolve()
    current = Path.home() / ".config/k8s-gitops"
    legacy = Path.home() / ".config/cloudlab"
    return (legacy if legacy.is_dir() and not current.exists() else current).resolve()


HOME = config_home()
HOST = os.environ.get("PVE_HOST") or "192.168.2.10"
DNS = {**{x: "192.168.2.200" for x in ("draw", "speedtest", "ntfy", "dex")}, "auth": "192.168.2.100"}
STATE = "TENCENTCLOUD_SECRET_ID TENCENTCLOUD_SECRET_KEY STATE_BUCKET STATE_REGION".split()
CLOUDFLARE = "CLOUDFLARE_API_TOKEN TF_VAR_token_provisioner TF_VAR_account_id TF_VAR_tunnel_id".split()
PLATFORM = "AGE_IDENTITY GRAFANA_CLIENT NTFY_PUBLISHER NTFY_SUBSCRIBER".split()
RESTIC = "RESTIC_REPOSITORY RESTIC_PASSWORD AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY".split()
SOURCE = ["AGE_IDENTITY", "SOURCE_CONFIG", "SSH_PUBLIC"] + RESTIC
GROUPS = {
    "backup": SOURCE,
    "check-backup": ["AGE_IDENTITY"],
    "init": STATE,
    "plan": STATE + CLOUDFLARE,
    "external": STATE + CLOUDFLARE,
    "preflight": PLATFORM,
    "doctor": STATE + CLOUDFLARE + PLATFORM,
    "up": STATE + CLOUDFLARE + PLATFORM,
    "rebuild": STATE + PLATFORM,
    "activate": STATE + PLATFORM,
}
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes"]
TARGET = "root@" + HOST
CONTROL = str(HOME / "api.sock")
CONFIG = HOME / "talos.yaml"
RECOVERY = ["python3", "infrastructure/proxmox/rebuild/recovery.py"]


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def read(*args, **kwargs):
    return run(*args, stdout=subprocess.PIPE, **kwargs).stdout


def router():
    print("# LAN 192.168.2.1/24. Keep .10 and .200 outside dynamic DHCP.")
    print("dhcp-range=192.168.2.120,192.168.2.199,255.255.255.0,12h")
    for i in range(3):
        print(f"dhcp-host=02:29:23:30:00:0{i},192.168.2.10{i},talos-10{i}")
    for name, ip in DNS.items():
        print(f"host-record={name}.lab.fullstackjam.com,{ip}")


def inject(action):
    refs = {}
    file = HOME / "refs.env"
    for line in file.read_text().splitlines() if file.exists() else []:
        if not line.strip() or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        require(key not in refs and re.fullmatch(r"op://[^/\s]+/[^/\s]+/[^\s]+", value),
                "Use unique NAME=op://vault/item/field references only")
        if not value.startswith("op://VAULT/ITEM/"):
            refs[key] = value
    require("BACKUP_ENV" not in refs, "Replace BACKUP_ENV with four restic references per infrastructure/ansible/README.md")
    for backup_key, state_key in zip(RESTIC[2:], STATE[:2]):
        if backup_key in refs:
            require(refs[backup_key] != refs.get(state_key), "Separate COS backup and Terraform state credentials")
    if action == "credentials":
        for name, group in GROUPS.items():
            missing = [k for k in group if k not in refs]
            print(name, "missing " + ", ".join(missing) if missing else "references configured")
        return
    keys = GROUPS[action].copy()
    if "KANIDM_CLIENT" in refs and "GRAFANA_CLIENT" in keys:
        keys.append("KANIDM_CLIENT")
    for key in keys:
        require(key in refs, "Missing reference for " + key)
    managed = set(STATE + CLOUDFLARE + PLATFORM + SOURCE + ["KANIDM_CLIENT", "KUBECONFIG", "SOPS_AGE_KEY"])
    env = {k: v for k, v in os.environ.items() if k not in managed and not v.startswith("op://")}
    env.update({key: refs[key] for key in keys})
    os.execvpe("op", ["op", "run", "--", sys.executable, __file__, action, *keys], env)


def backup(tmp, values, recipient):
    seed = tmp / "cloudlab-seed"
    args = []
    backup_env = []
    for key in RESTIC:
        value = values[key]
        require(value and not any(x in value for x in ("\n", "\r", "\x00", "'", "\\")),
                "Invalid backup field " + key)
        backup_env.append(f"{key}='{value}'")
    values["BACKUP_ENV"] = "\n".join(backup_env)
    for key, flag in (("SOURCE_CONFIG", "kubeconfig"), ("BACKUP_ENV", "backup-env"), ("SSH_PUBLIC", "ssh-pub")):
        path = tmp / key
        path.write_text(values[key].rstrip() + "\n")
        args.extend(["--" + flag, path])
    run(*RECOVERY, "export", *args, "--destination", seed)
    work = tmp / "verify"
    work.mkdir()
    run(*RECOVERY, "prepare", seed, work, os.environ.get("SNAPSHOT", "latest"))
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        tar.add(seed, arcname=seed.name)
    data = archive.getvalue()
    encrypted = read("age", "-r", recipient, input=data)
    require(read("age", "-d", "-i", tmp / "key", input=encrypted) == data, "Archive verification failed")
    dest = HOME / "recovery-seed.age"
    with tempfile.NamedTemporaryFile(dir=HOME, delete=False) as output:
        output.write(encrypted)
    os.replace(output.name, dest)
    print("Verified recovery archive:", dest)


def doctor():
    for tool in "age sops restic git ssh ansible-playbook terraform kubectl flux helm jq yq curl".split():
        require(shutil.which(tool), "Missing " + tool)
    for name, ip in DNS.items():
        require(socket.gethostbyname(name + ".lab.fullstackjam.com") == ip, "Check LAN DNS for " + name)
    run(*SSH, TARGET, """set -eu
test "$(hostname -s)" = pve
test ! -e /etc/pve/corosync.conf
test ! -e /etc/network/interfaces.new
grep -qw avx /proc/cpuinfo
ip link show vmbr0 >/dev/null
pvesm status --storage local | grep -w active
pvesm status --storage local-zfs | awk '$3=="active" && $6>=696*1024*1024 {print; ok=1} END {exit !ok}'
for i in 100 101 102; do
    test ! -e /etc/pve/lxc/$i.conf
    test ! -e /etc/pve/qemu-server/$i.conf
done
curl -fsSI --max-time 15 https://github.com/ >/dev/null
curl -fsS --max-time 15 https://factory.talos.dev/ >/dev/null
""")
    print("Fresh-host checks passed. Review available storage and ZFS headroom above.")


def connect():
    if Path(CONTROL).exists():
        run(*SSH, "-S", CONTROL, "-O", "check", TARGET)
    else:
        run(*SSH, "-M", "-S", CONTROL, "-fNT", "-o", "ExitOnForwardFailure=yes",
            "-L", "127.0.0.1:16444:172.29.233.10:6443", TARGET)
    with tempfile.TemporaryDirectory(dir=HOME) as directory:
        path = Path(directory) / "config"
        path.write_bytes(read(*SSH, TARGET, "cat /var/lib/cloudlab-talos/kubeconfig"))
        kube = ["kubectl", "--kubeconfig", path]
        run(*kube, "config", "set-cluster", "cloudlab", "--server=https://127.0.0.1:16444")
        server = read(*kube, "config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}")
        require(server == b"https://127.0.0.1:16444", "Unexpected Kubernetes endpoint")
        run(*kube, "--request-timeout=10s", "get", "nodes", "talos-100", "talos-101", "talos-102")
        path.replace(CONFIG)
    print("Dedicated KUBECONFIG:", CONFIG)


def verify(active=False):
    connect()
    run("./scripts/smoke.sh", env=dict(os.environ, KUBECONFIG=str(CONFIG), ACTIVATE=str(int(active))))
    if active:
        run(*SSH, TARGET, "systemctl is-active cloudlab-backup.timer")


def main(action, keys):
    os.umask(0o077)
    os.environ.pop("KUBECONFIG", None)
    if action == "config-home":
        return print(HOME)
    if action == "router":
        return router()
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", HOST), "Invalid PVE_HOST")
    require(not HOME.is_relative_to(Path.cwd()), "Keep K8S_GITOPS_HOME outside Git")
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(HOME.stat().st_uid == os.getuid() and not HOME.stat().st_mode & 0o077, "Use a private 0700 directory")
    if action == "setup-ssh":
        from setup_ssh import setup
        return setup(TARGET)
    if action == "kubeconfig":
        return connect()
    if action == "disconnect":
        return run(*SSH, "-S", CONTROL, "-O", "exit", TARGET)
    if action == "verify":
        return verify(os.environ.get("ACTIVATE") == "1")
    if action == "activate":
        require(os.environ.get("OLD_OFFLINE") == "1", "Confirm old connector and writers stopped with OLD_OFFLINE=1")
    if not keys:
        return inject(action)
    values = {key: os.environ.pop(key) for key in keys}
    os.environ.pop("OP_SERVICE_ACCOUNT_TOKEN", None)
    require(all(v.strip() and not v.startswith("op://") for v in values.values()), "Missing 1Password value")
    os.environ.update(PVE_HOST=HOST, ACTIVATE="0")
    with tempfile.TemporaryDirectory(dir=HOME) as directory:
        tmp = Path(directory)
        if "AGE_IDENTITY" in values:
            (tmp / "key").write_text(values.pop("AGE_IDENTITY").strip() + "\n")
            recipient = read("age-keygen", "-y", tmp / "key").decode().strip()
            if action == "backup":
                return backup(tmp, values, recipient)
            os.environ.update(SOPS_AGE_KEY_FILE=str(tmp / "key"), AGE_RECIPIENT=recipient,
                              SETTINGS=str(HOME / "platform.sops.json"), SEED=str(HOME / "recovery-seed.age"))
            if action == "check-backup":
                from seed import read_archive
                extracted = tmp / "seed"
                extracted.mkdir()
                for name, data in read_archive().items():
                    (extracted / name).write_bytes(data)
                work = tmp / "restore"
                work.mkdir()
                run(*RECOVERY, "prepare", extracted, work, os.environ.get("SNAPSHOT", "latest"), "--read-only",
                    env=dict(os.environ, RESTIC_CACHE_DIR=str(tmp / "cache")))
                print("Verified archived credentials, Kuma database and MongoDB gzip stream.")
                return
            if action == "activate":
                verify()
            if action == "doctor":
                doctor()
            credentials = {key: values.pop(key, "") for key in PLATFORM[1:] + ["KANIDM_CLIENT"]}
            run("python3", "scripts/seed.py", "check", env={**os.environ, **credentials})
        if action in ("doctor", "up", "rebuild", "activate", "preflight"):
            run("make", "_preflight")
        if action in ("doctor", "preflight"):
            return
        backend = tmp / "state.tfbackend"
        backend.write_text("".join(f"{key} = {json.dumps(values.pop('STATE_' + key.upper()))}\n"
                                   for key in ("bucket", "region")))
        os.environ["TF_BACKEND"] = str(backend)
        os.environ.update(values)
        run("make", "_init")
        if action in ("plan", "external", "up"):
            run("terraform", "-chdir=infrastructure/terraform/cloudflare", "plan" if action == "plan" else "apply", "-input=false" if action == "plan" else "-input=true")
        if action in ("up", "rebuild", "activate"):
            for key in CLOUDFLARE:
                os.environ.pop(key, None)
            os.environ["ACTIVATE"] = str(int(action == "activate"))
            run("ansible-playbook", "-i", HOST + ",", "infrastructure/ansible/site.yml")
            if action == "activate":
                for key in STATE[:2]:
                    os.environ.pop(key, None)
                verify(True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
