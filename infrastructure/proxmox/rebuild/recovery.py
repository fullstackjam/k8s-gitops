#!/usr/bin/env python3
"""Prepare private rebuild inputs and recover the two COS application exports."""

import argparse
from contextlib import closing
import gzip
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import subprocess

SECRET_KEYS = {
    ("cloudlab-lab", "health-auto-export"): {
        "mongo-root-password", "mongo-app-password", "read-token", "write-token",
    },
    ("cloudlab-lab", "grafana-admin"): {"admin-user", "admin-password"},
    ("cloudlab-lab", "grafana-health-auto-export-datasource"): {"health-auto-export.yaml"},
    ("cloudlab-lab", "cloudlab-alertmanager"): {"alertmanager.yaml"},
    ("infra", "cloudflared"): {"token"},
}
BACKUP_KEYS = {"RESTIC_REPOSITORY", "RESTIC_PASSWORD", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"}
EXPORTS = ("kuma.db", "health-auto-export.archive.gz")
USERS_QUERY = """
const {DatabaseSync}=require("node:sqlite");
const db=new DatabaseSync("/app/data/kuma.db",{readOnly:true});
const columns=db.prepare("PRAGMA table_info(user)").all().map(x=>x.name);
console.log(JSON.stringify({columns,rows:db.prepare("SELECT * FROM user ORDER BY id").all()}));
"""


def invoke(command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def backup_env(path):
    env = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, sep, value = line.partition("=")
        if name not in BACKUP_KEYS or not sep or name in env:
            raise ValueError("Unexpected field in backup.env")
        parsed = shlex.split(value)
        if len(parsed) != 1 or not parsed[0]:
            raise ValueError("Invalid value in backup.env")
        env[name] = parsed[0]
    if env.keys() != BACKUP_KEYS:
        raise ValueError("backup.env is incomplete")
    return {**os.environ, **env, "AWS_DEFAULT_REGION": "na-ashburn"}


def selected_secrets(path):
    items = json.loads(path.read_text())
    found = {}
    for item in items:
        meta = item["metadata"]
        identity = (meta["namespace"], meta["name"])
        keys = SECRET_KEYS.get(identity)
        if identity in found or keys is None or set(item["data"]) != keys:
            raise ValueError("Unexpected recovery Secret or key set")
        if any(not value for value in item["data"].values()):
            raise ValueError("Recovery Secret has an empty value")
        if identity[1] == "grafana-health-auto-export-datasource":
            if meta.get("labels", {}).get("grafana_datasource") != "1":
                raise ValueError("Grafana's data source Secret is missing its provisioning label")
        found[identity] = item
    if found.keys() != SECRET_KEYS.keys():
        raise ValueError("Recovery Secrets are incomplete")
    return found


def check_source(nodes):
    expected = {"talos-100", "talos-101", "talos-102"}
    if len(nodes) != 3 or {node["metadata"]["name"] for node in nodes} != expected:
        raise ValueError("Unexpected Talos source nodes")
    for node in nodes:
        status = node["status"]
        if ("node-role.kubernetes.io/control-plane" not in node["metadata"].get("labels", {})
                or not status["nodeInfo"]["osImage"].startswith("Talos")
                or not any(c["type"] == "Ready" and c["status"] == "True" for c in status["conditions"])):
            raise ValueError("Expected three Ready Talos control-plane nodes")


def export_seed(args):
    args.destination.mkdir(mode=0o700)
    backup_env(args.backup_env)
    kube = ["kubectl", "--kubeconfig", str(args.kubeconfig)]
    check_source(json.loads(invoke(kube + ["get", "nodes", "-o", "json"],
                                   stdout=subprocess.PIPE).stdout)["items"])
    items = []
    for (namespace, name), keys in SECRET_KEYS.items():
        secret = json.loads(invoke(kube + ["-n", namespace, "get", "secret", name, "-o", "json"],
                                   stdout=subprocess.PIPE).stdout)
        meta = {"namespace": namespace, "name": name}
        if name == "grafana-health-auto-export-datasource":
            meta["labels"] = {"grafana_datasource": secret["metadata"]["labels"]["grafana_datasource"]}
        items.append({"apiVersion": "v1", "kind": "Secret", "type": secret.get("type", "Opaque"),
                      "metadata": meta,
                      "data": {key: secret["data"][key] for key in sorted(keys)}})
    (args.destination / "secrets.json").write_text(json.dumps(items))
    selected_secrets(args.destination / "secrets.json")
    users = json.loads(invoke(kube + ["-n", "cloudlab-lab", "exec", "deploy/uptime-kuma", "--",
                                      "node", "--no-warnings", "-e", USERS_QUERY],
                              stdout=subprocess.PIPE).stdout)
    if not users.get("rows"):
        raise ValueError("Kuma has no administrator to preserve")
    (args.destination / "kuma-users.json").write_text(json.dumps(users))
    shutil.copyfile(args.backup_env, args.destination / "backup.env")
    shutil.copyfile(args.ssh_pub, args.destination / "ssh.pub")
    print("Saved private recovery inputs.")


def restore_kuma(incoming, users):
    # Close before renaming so SQLite checkpoints the restored users into the main file.
    with closing(sqlite3.connect(incoming)) as db, db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("Kuma export failed its SQLite integrity check")
        columns = [row[1] for row in db.execute("PRAGMA table_info(user)")]
        if users["columns"] != columns or not users["rows"] or "id" not in columns:
            raise ValueError("Kuma seed users do not match the database schema")
        if db.execute("SELECT count(*) FROM user").fetchone()[0]:
            raise ValueError("Expected a sanitized Kuma export")
        db.executemany("INSERT INTO user VALUES (" + ",".join("?" for _ in columns) + ")",
                       [[row[column] for column in columns] for row in users["rows"]])
        owner = users["rows"][0]["id"]
        db.execute("UPDATE monitor SET user_id=?", (owner,))
        db.execute("UPDATE monitor SET active=0 WHERE type NOT IN ('http','group') "
                   "OR (type='http' AND COALESCE(method,'') != 'GET')")
    with closing(sqlite3.connect(incoming.resolve().as_uri() + "?immutable=1", uri=True)) as check:
        if check.execute("SELECT count(*) FROM user").fetchone()[0] != len(users["rows"]):
            raise ValueError("Restored Kuma users missing from the standalone database")


def selected_snapshot(seed, requested):
    archived = seed / "snapshot-id"
    if not archived.exists():
        return requested
    snapshot = archived.read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{64}", snapshot):
        raise ValueError("Invalid archived snapshot ID")
    if requested != "latest" and not snapshot.startswith(requested):
        raise ValueError("Snapshot differs from the verified recovery archive")
    return snapshot


def prepare_snapshot(args):
    seed, work = args.seed, args.workspace
    selected_secrets(seed / "secrets.json")
    if not (seed / "ssh.pub").stat().st_size:
        raise ValueError("ssh.pub is empty")
    users = json.loads((seed / "kuma-users.json").read_text())
    env = backup_env(seed / "backup.env")
    restic = ["restic", "-o", "s3.bucket-lookup=dns"]
    if args.read_only:
        restic.append("--no-lock")
    def read(*arguments):
        return invoke(restic + list(arguments), env=env, stdout=subprocess.PIPE).stdout
    args.snapshot = selected_snapshot(seed, args.snapshot)
    pin = work / "snapshot-id"
    if pin.exists():
        snapshot = pin.read_text().strip()
        if args.snapshot != "latest" and not snapshot.startswith(args.snapshot):
            raise ValueError("This rebuild is already pinned to a different snapshot")
    else:
        snapshots = json.loads(read("snapshots", "--json", "--host", "cloudlab", "--tag", "cloudlab"))
        if args.snapshot == "latest":
            snapshot = max(snapshots, key=lambda item: item["time"])["id"]
        else:
            matches = [item["id"] for item in snapshots if item["id"].startswith(args.snapshot)]
            if len(matches) != 1:
                raise ValueError("Snapshot prefix must identify exactly one COS snapshot")
            snapshot = matches[0]
        if args.read_only:
            print("COS snapshot time", next(i["time"] for i in snapshots if i["id"] == snapshot), flush=True)
        pin.write_text(snapshot + "\n")
    if not re.fullmatch(r"[0-9a-f]{64}", snapshot):
        raise ValueError("Invalid snapshot ID")
    if all((work / name).is_file() for name in EXPORTS):
        print(snapshot)
        return
    files = {name: [] for name in EXPORTS}
    for line in read("ls", "--json", snapshot).splitlines():
        item = json.loads(line)
        name = item.get("name")
        if item.get("struct_type") == "node" and item.get("type") == "file" and name in files:
            files[name].append(item["path"])
    for name, paths in files.items():
        if len(paths) != 1:
            raise ValueError(f"Expected exactly one {name} in the selected snapshot")
        with (work / (name + ".incoming")).open("wb") as output:
            invoke(restic + ["dump", snapshot, paths[0]], env=env, stdout=output)
    with gzip.open(work / (EXPORTS[1] + ".incoming"), "rb") as archive:
        while archive.read(1024 * 1024):
            pass
    incoming = work / "kuma.db.incoming"
    restore_kuma(incoming, users)
    for name in EXPORTS:
        (work / (name + ".incoming")).replace(work / name)
    print(snapshot)


def emit_secrets(args):
    items = selected_secrets(args.seed / "secrets.json")
    selected = [value for (namespace, name), value in items.items() if (name == "cloudflared") == args.tunnel]
    print(json.dumps({"apiVersion": "v1", "kind": "List", "items": selected}))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(required=True)
    seed = modes.add_parser("export")
    for name in ("kubeconfig", "backup-env", "ssh-pub", "destination"):
        seed.add_argument("--" + name, required=True, type=Path)
    seed.set_defaults(run=export_seed)
    stage = modes.add_parser("prepare")
    stage.add_argument("seed", type=Path)
    stage.add_argument("workspace", type=Path)
    stage.add_argument("snapshot")
    stage.add_argument("--read-only", action="store_true")
    stage.set_defaults(run=prepare_snapshot)
    secrets = modes.add_parser("secrets")
    secrets.add_argument("seed", type=Path)
    secrets.add_argument("--tunnel", action="store_true")
    secrets.set_defaults(run=emit_secrets)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
