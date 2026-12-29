"""k8s-gitops Kanidm operator. Never print credentials or credential reset URLs."""
import base64
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode

if __package__:
    from . import gitops
else:
    import gitops

HOST = "auth.lab.fullstackjam.com"
ORIGIN = f"https://{HOST}:30444"
GROUP = "cloudlab_dex_users"
CALLBACK = "https://dex.lab.fullstackjam.com/callback"
SCOPES = ["openid", "profile", "email", "groups"]
NS = "cloudlab-lab"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def run(*args, data=None):
    proc = subprocess.run(args, input=data, capture_output=True, timeout=90)
    check(not proc.returncode, f"{args[0]} {args[1]} failed. Check access before retrying.")
    return proc.stdout


def kube(*args, data=None):
    return run("kubectl", "--kubeconfig", str(CONFIG), *args, data=data)


def obj(namespace, kind, name):
    raw = kube("-n", namespace, "get", kind, name, "--ignore-not-found", "-o", "json")
    return json.loads(raw) if raw else None


def vault(action, *args, payload=None):
    cli = (["op-dev", "item", action] if shutil.which("op-dev")
           else ["op", "item", action, "--vault", "Dev"])
    return json.loads(run(*cli, *args, "--format=json", data=payload))


def lookup(title):
    matches = [item for item in vault("list") if item["title"] == title]
    check(len(matches) <= 1, "Ambiguous 1Password item title.")
    if matches:
        item = vault("get", matches[0]["id"])
        password = next((f.get("value") for f in item["fields"] if f["id"] == "password"), None)
        check(password, "Missing 1Password password field.")
        return password


def save(title, username, value):
    check(value and not lookup(title), "Refusing to overwrite an existing 1Password item.")
    item = {"title": title, "category": "LOGIN", "urls": [{"href": ORIGIN, "primary": True}],
            "fields": [{"id": "username", "label": "username", "type": "STRING",
                        "purpose": "USERNAME", "value": username},
                       {"id": "password", "label": "password", "type": "CONCEALED",
                        "purpose": "PASSWORD", "value": value}]}
    created = vault("create", "-", payload=json.dumps(item).encode())
    fields = vault("get", created["id"])["fields"]
    check(any(f["id"] == "password" and f.get("value") == value for f in fields),
          "1Password readback failed.")


class Kanidm:
    def __init__(self):
        self.headers = {"Content-Type": "application/json"}
        self.address = str(ipaddress.IPv4Address(os.environ.get("KANIDM_IP") or "192.168.2.100"))

    def call(self, path, body=None):
        conn = http.client.HTTPSConnection(HOST, 30444, timeout=20)
        try:
            with socket.create_connection((self.address, 30444), timeout=20) as sock:
                conn.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=HOST)
                conn.request("GET" if body is None else "POST", "/v1/" + path,
                             None if body is None else json.dumps(body), self.headers)
                response = conn.getresponse()
                check(response.status == 200, f"Kanidm {path} returned HTTP {response.status}.")
                key = "X-KANIDM-AUTH-SESSION-ID"
                if response.getheader(key):
                    self.headers[key] = response.getheader(key)
                return json.loads(response.read() or b"null")
        finally:
            conn.close()

    def login(self, password, write):
        for step in ({"init2": {"username": "idm_admin", "issue": "token", "privileged": write}},
                     {"begin": "password"}, {"cred": {"password": password}}):
            state = self.call("auth", {"step": step})["state"]
            check("denied" not in state, "Kanidm denied authentication.")
        self.headers.pop("X-KANIDM-AUTH-SESSION-ID", None)
        self.headers["Authorization"] = "Bearer " + state["success"]


def admin_password(title, uid, initialize):
    password = lookup(title)
    if password:
        return password
    check(initialize, "No matching administrator in Dev. Check the Kanidm volume and item.")
    marker = obj(NS, "configmap", "kanidm-first-boot")
    check(marker and marker["data"]["uid"] == uid, "Refusing recovery on an existing identity volume.")
    # Consume a single-use authorization before running the non-idempotent recovery.
    kube("-n", NS, "delete", "configmap", "kanidm-first-boot",
         "--ignore-not-found=false")
    result = kube("-n", NS, "exec", "deploy/kanidm", "--", "kanidmd", "scripting",
                  "recover-account", "idm_admin", "-c", "/data/server.toml")
    password = json.loads(result.splitlines()[-1])["output"]
    save(title, "idm_admin", password)
    return password


def register(call, title):
    group = call("group/" + GROUP)
    if not group:
        call("group", {"attrs": {"name": [GROUP]}})
    dex = call("oauth2/dex")
    if not dex:
        check(not lookup(title), "Dex credentials already exist for this volume. Check registration.")
        call("oauth2/_basic", {"attrs": {
            "name": ["dex"], "displayname": ["k8s-gitops Dex"],
            "oauth2_rs_origin_landing": ["https://grafana.fullstackjam.com/login/generic_oauth"],
            "oauth2_strict_redirect_uri": ["true"]}})
        dex = call("oauth2/dex")
    attrs = dex["attrs"]
    check(attrs.get("oauth2_strict_redirect_uri") == ["true"] and
          attrs.get("oauth2_allow_insecure_client_disable_pkce", ["false"]) == ["false"] and
          attrs.get("oauth2_rs_origin", []) in ([], [CALLBACK]) and
          attrs.get("displayname") in (["k8s-gitops Dex"], ["CloudLab Dex"]), "Unexpected existing Dex registration.")
    if not attrs.get("oauth2_rs_origin"):
        call("oauth2/dex/_attr/oauth2_rs_origin", [CALLBACK])
    maps = attrs.get("oauth2_rs_scope_map", [])
    if not maps:
        call("oauth2/dex/_scopemap/" + GROUP, SCOPES)
        maps = call("oauth2/dex")["attrs"]["oauth2_rs_scope_map"]
    check(len(maps) == 1 and maps[0].startswith(GROUP + "@") and
          set(re.findall(r'"([^"]+)"', maps[0])) == set(SCOPES), "Unexpected Dex scope map.")
    secret = call("oauth2/dex/_basic_secret")
    check(secret, "Missing Dex client secret.")
    current = lookup(title)
    if not current:
        save(title, "dex", secret)
    else:
        check(current == secret, "Dex and 1Password disagree. No credentials overwritten.")
    return secret


def enroll(secret):
    expected = base64.b64encode(secret.encode()).decode()
    src = obj("identity-inputs", "secret", "clients")["data"]
    enrollment = {"config": {"enablePasswordDB": False}}
    if src["kanidm"] != expected or json.loads(base64.b64decode(src["enrollment"])) != enrollment:
        patch = {"stringData": {"kanidm": secret, "enrollment": json.dumps(enrollment)}}
        kube("-n", "identity-inputs", "patch", "secret", "clients", "--type=merge",
             "--patch-file=/dev/stdin", data=json.dumps(patch).encode())
    enrollment_value = obj("identity-inputs", "secret", "clients")["data"]["enrollment"]
    stamp = str(time.time_ns())
    kube("-n", NS, "annotate", "externalsecret", "dex-secrets", "force-sync=" + stamp, "--overwrite")
    for _ in range(40):
        data = obj(NS, "secret", "dex-secrets")["data"]
        if data["KANIDM_CLIENT_SECRET"] == expected and data["enrollment.yaml"] == enrollment_value:
            break
        time.sleep(3)
    else:
        raise SystemExit("External Secrets did not sync the Dex client.")
    kube("-n", NS, "annotate", "helmrelease", "dex", "reconcile.fluxcd.io/requestedAt=" + stamp, "--overwrite")
    for _ in range(60):
        status = obj(NS, "helmrelease", "dex")["status"]
        if status.get("lastHandledReconcileAt") == stamp and any(
                c["type"] == "Ready" and c["status"] == "True" for c in status["conditions"]):
            print("Dex enrollment reconciled.")
            return
        time.sleep(4)
    raise SystemExit("Dex did not become ready after enrollment.")


def person(call, action, name, display, email):
    check(re.fullmatch("[a-z][a-z0-9_-]{0,63}", name) and name not in {"admin", "idm_admin", "anonymous"},
          "Specify a regular account with USERNAME.")
    existing = call("person/" + name)
    if action == "onboard-user":
        check(display.strip() and re.fullmatch(r"[^@\s]+@[^@\s]+", email), "Set FULLNAME and EMAIL.")
        if existing:
            attrs = existing["attrs"]
            check(attrs.get("displayname") == [display] and email in attrs.get("mail", []),
                  "Existing identity differs. No changes made.")
            print("Account already exists. Membership and credentials unchanged.")
            return
        check(call("group/" + GROUP), "Run make identity-init first.")
        call("person", {"attrs": {"name": [name], "displayname": [display], "mail": [email]}})
        call("group/" + GROUP + "/_attr/member", [name])
    else:
        check(existing, "No such person.")
    intent = call("person/" + name + "/_credential/_update_intent/900")
    check(intent.get("token"), "Kanidm returned no reset token.")
    with tempfile.NamedTemporaryFile(mode="w", dir=gitops.HOME, prefix="kanidm-link-", delete=False) as f:
        f.write(ORIGIN + "/ui/reset?" + urlencode({"token": intent["token"]}) + "\n")
    print("Private setup link saved to", f.name, "(15 minutes). Remove after delivery.")


def main(action):
    global CONFIG
    os.umask(0o077)
    home = gitops.HOME
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    check(not home.is_relative_to(Path.cwd()) and home.stat().st_uid == os.getuid()
          and not home.stat().st_mode & 0o077, "Use a private K8S_GITOPS_HOME outside Git.")
    if os.environ.get("IDENTITY_KUBECONFIG"):
        CONFIG = Path(os.environ["IDENTITY_KUBECONFIG"]).resolve(strict=True)
    else:
        gitops.main("kubeconfig", [])
        CONFIG = gitops.CONFIG
    uid = obj(NS, "pvc", "kanidm")["metadata"]["uid"]
    check(uid, "Missing identity volume UID.")
    legacy = uid == os.environ.get("KANIDM_EXISTING_UID")
    prefix = "CloudLab" if legacy else "k8s-gitops"
    suffix = "" if legacy else " " + uid
    api = Kanidm()
    init = action == "identity-init"
    password = admin_password(f"{prefix} Kanidm idm_admin" + suffix, uid, init and not legacy)
    api.login(password, action != "list-users")
    try:
        if init:
            enroll(register(api.call, f"{prefix} Kanidm Dex" + suffix))
        elif action == "list-users":
            for item in api.call("person"):
                attrs = item["attrs"]
                print(json.dumps({k: attrs.get(k, []) for k in ("name", "displayname", "mail")}, ensure_ascii=False))
        else:
            check(action in ("onboard-user", "reset-password"), "Unknown command.")
            person(api.call, action, *(os.environ.get(k, "") for k in ("USERNAME", "FULLNAME", "EMAIL")))
    finally:
        api.call("logout")


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, http.client.HTTPException) as error:
        sys.exit(f"Identity operation failed ({type(error).__name__}). Check the server and vault before retrying.")
