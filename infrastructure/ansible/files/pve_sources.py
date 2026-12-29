"""Plan PVE 9 installer source changes without writing to the host."""
import json
from pathlib import Path
import re


MIRROR = "https://mirrors.ustc.edu.cn"
PVE = f"""Types: deb
URIs: {MIRROR}/proxmox/debian/pve
Suites: trixie
Components: pve-no-subscription
Signed-By: /usr/share/keyrings/proxmox-archive-keyring.gpg
"""
PVE_FILE = "pve-no-subscription.sources"
ENTERPRISE = {
    "pve-enterprise.sources": ("pve", "pve-enterprise"),
    "ceph.sources": ("ceph-tentacle", "enterprise"),
}


def fields(block):
    """Accept only the single-line deb822 fields used by the installer."""
    values = {}
    for line in block.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        key, sep, value = line.partition(": ")
        if not sep or key in values or not value:
            raise ValueError("Unexpected or duplicate deb822 field")
        values[key] = value
    return values


def plan(apt):
    parts = apt / "sources.list.d"
    legacy = apt / "sources.list"
    if legacy.exists() and re.search(r"(?m)^\s*deb(?:-src)?\s", legacy.read_text()):
        raise ValueError("Review non-installer /etc/apt/sources.list before provisioning")
    inputs = {}
    for path in sorted(parts.iterdir()):
        if path.suffix not in (".list", ".sources"):
            continue
        if path.is_symlink() or path.name not in {*ENTERPRISE, "debian.sources", PVE_FILE}:
            raise ValueError(f"Review custom APT source {path.name} before provisioning")
        inputs[path.name] = path.read_text()
    if PVE_FILE in inputs and inputs[PVE_FILE] != PVE:
        raise ValueError("Unexpected existing PVE community repository")
    result = {PVE_FILE: PVE}
    for name, (repo, component) in ENTERPRISE.items():
        if name not in inputs:
            continue
        text = inputs[name]
        entry = fields(text)
        enabled = entry.pop("Enabled", "yes")
        if enabled not in ("yes", "no") or entry != {
            "Types": "deb", "URIs": f"https://enterprise.proxmox.com/debian/{repo}",
            "Suites": "trixie", "Components": component,
            "Signed-By": "/usr/share/keyrings/proxmox-archive-keyring.gpg",
        }:
            raise ValueError(f"Unexpected installer source {name}")
        result[name] = re.sub(r"(?m)^Enabled:.*\n?", "", text).rstrip() + "\nEnabled: no\n"

    debian = inputs.get("debian.sources", "")
    blocks = re.split(r"\n\s*\n", debian.strip())
    suites = set()
    for block in blocks:
        entry = fields(block)
        security = entry.get("Suites") == "trixie-security"
        repo = "debian-security" if security else "debian"
        host = "security.debian.org" if security else "deb.debian.org"
        uri = entry.pop("URIs", "").rstrip("/")
        if uri not in (f"http://{host}/{repo}", f"https://{host}/{repo}", f"{MIRROR}/{repo}"):
            raise ValueError("Expected installer Debian repository or the managed mirror")
        suite = "trixie-security" if security else "trixie trixie-updates"
        components = entry.pop("Components", "").split()
        if "main" not in components or entry != {
            "Types": "deb", "Suites": suite,
            "Signed-By": "/usr/share/keyrings/debian-archive-keyring.gpg",
        }:
            raise ValueError("Review custom Debian source fields before provisioning")
        suites.add(suite)
        debian = debian.replace(f"URIs: {uri}", f"URIs: {MIRROR}/{repo}")
    if len(blocks) != 2 or len(suites) != 2:
        raise ValueError("Both Debian and Debian security repositories are required")
    result["debian.sources"] = debian
    return {"sources": result, "pending": result != inputs}


if __name__ == "__main__":
    print(json.dumps(plan(Path("/etc/apt"))))
