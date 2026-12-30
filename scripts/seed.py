"""Build the Ansible payload on the operator workstation. Never log its contents."""
import argparse
import base64
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tarfile
import tempfile

import bcrypt
import yaml


def run(*argv, data=None):
    return subprocess.run(argv, input=data, stdout=subprocess.PIPE, check=True).stdout


def encrypted_settings():
    path = Path(os.environ["SETTINGS"])
    previous = {}
    if path.exists():
        previous = json.loads(run("sops", "decrypt", "--input-type", "json", "--output-type", "json", str(path)))
    if "GRAFANA_CLIENT" in os.environ:
        settings = {"grafana": os.environ["GRAFANA_CLIENT"],
                    "publisher": os.environ["NTFY_PUBLISHER"], "subscriber": os.environ["NTFY_SUBSCRIBER"]}
        if os.environ.get("KANIDM_CLIENT"):
            settings["kanidm"] = os.environ["KANIDM_CLIENT"]
    elif previous:
        return previous
    else:
        # Compatibility for standalone archive preparation outside the operator wrapper.
        settings = {key: secrets.token_urlsafe(32) for key in ("grafana", "subscriber", "publisher")}
    for key in ("subscriber", "publisher"):
        password = settings[key].encode()
        if not 1 <= len(password) <= 72:
            raise ValueError("ntfy requires 1 to 72 bytes")
        settings[key + "_hash"] = (previous[key + "_hash"] if settings[key] == previous.get(key)
                                    else bcrypt.hashpw(password, bcrypt.gensalt()).decode())
    if settings != previous:
        encrypted = run("sops", "encrypt", "--age", os.environ["AGE_RECIPIENT"],
                        "--input-type", "json", "--output-type", "json", "/dev/stdin",
                        data=json.dumps(settings).encode())
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            output.write(encrypted)
        os.replace(output.name, path)
    return json.loads(run("sops", "decrypt", "--input-type", "json", "--output-type", "json", str(path)))


def secret(namespace, name, values):
    if not all(isinstance(value, str) and value for value in values.values()):
        raise ValueError(f"Missing credentials for {name}")
    return {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name, "namespace": namespace},
            "data": {key: base64.b64encode(value.encode()).decode() for key, value in values.items()}}


def platform(settings, tokens):
    objects = [secret(ns, "cloudflare-api-token", {"value": tokens[ns]})
               for ns in ("external-dns", "cert-manager")]
    # Dex refuses to start if its only OIDC provider has not been registered.
    # Until enrollment, the local database is empty and gRPC is disabled.
    enrolled = bool(settings.get("kanidm"))
    objects.append(secret("identity-inputs", "clients", {
        "grafana": settings["grafana"],
        "kanidm": settings.get("kanidm") or "unenrolled",
        "enrollment": json.dumps({"config": {"enablePasswordDB": not enrolled,
                                             **({} if enrolled else {"connectors": []})}}),
    }))
    for name in ("publisher", "subscriber"):
        if not bcrypt.checkpw(settings[name].encode(), settings[name + "_hash"].encode()):
            raise ValueError("ntfy password and bcrypt hash disagree")
    objects.append(secret("cloudlab-lab", "ntfy-auth", {
        "NTFY_AUTH_USERS": ",".join(f"{name}:{settings[name + '_hash']}:user"
                                   for name in ("publisher", "subscriber")),
        "NTFY_AUTH_ACCESS": "publisher:alerts:wo,subscriber:alerts:ro",
    }))
    return {"apiVersion": "v1", "kind": "List", "items": objects}


def notifications(items, settings):
    alert = next(item for item in items if item["metadata"]["name"] == "cloudlab-alertmanager")
    cfg = yaml.safe_load(base64.b64decode(alert["data"]["alertmanager.yaml"]))
    # Preserve the original routing tree and silence rules. Mirror only actionable alerts.
    name = "cloudlab-local-ntfy"
    if not any(r["name"] == name for r in cfg["receivers"]):
        cfg["route"].setdefault("routes", []).insert(0, {
            "receiver": name, "matchers": ['severity=~"warning|critical"'], "continue": True})
        # A parent receiver is normally the fallback when no child matches.
        old = cfg["route"]["routes"][1:]
        original = {k: v for k, v in cfg["route"].items() if k != "routes"}
        if old:
            original["routes"] = old
        cfg["route"]["routes"][1:] = [original]
        cfg["receivers"].append({"name": name})
    receiver = next(r for r in cfg["receivers"] if r["name"] == name)
    receiver["webhook_configs"] = [{
        "url": "http://ntfy.cloudlab-lab.svc:8080/alerts", "send_resolved": True, "max_alerts": 1,
        "http_config": {"basic_auth": {"username": "publisher", "password": settings["publisher"]}},
    }]
    alert["data"]["alertmanager.yaml"] = base64.b64encode(yaml.safe_dump(cfg).encode()).decode()


def read_archive():
    raw = run("age", "--decrypt", "-i", os.environ["SOPS_AGE_KEY_FILE"], os.environ["SEED"])
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as archive:
        names = ["ssh.pub", "backup.env", "secrets.json", "kuma-users.json"]
        if "cloudlab-seed/snapshot-id" in archive.getnames():
            names.append("snapshot-id")
        for name in names:
            member = archive.getmember("cloudlab-seed/" + name)
            if not member.isfile() or member.size > 2**22:
                raise ValueError("Invalid recovery archive")
            files[name] = archive.extractfile(member).read()
    return files


def bundle():
    files = read_archive()
    settings = encrypted_settings()
    tokens = json.loads(run("terraform", "-chdir=infrastructure/terraform/cloudflare", "output", "-json", "dns_tokens"))
    items = json.loads(files["secrets.json"])
    notifications(items, settings)
    files["secrets.json"] = json.dumps(items).encode()
    files["platform.json"] = json.dumps(platform(settings, tokens)).encode()
    return files


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["export", "prepare", "check"])
    parser.add_argument("--directory", type=Path)
    args = parser.parse_args()
    if args.action == "check":
        read_archive()
        encrypted_settings()
        print("Encrypted platform settings verified.")
    elif args.action == "prepare" and args.directory:
        files = bundle()
        args.directory.mkdir(mode=0o700)
        for name, data in files.items():
            (args.directory / name).write_bytes(data)
    elif args.action == "export" and not sys.stdout.isatty():
        print(json.dumps({k: base64.b64encode(v).decode() for k, v in bundle().items()}))
    else:
        parser.error("Use make up or prepare --directory NEW_DIRECTORY")
