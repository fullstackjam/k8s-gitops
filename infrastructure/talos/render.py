"""Render private Talos NoCloud media from one shared cluster identity."""
from pathlib import Path
import argparse
import os
import subprocess
import tempfile

import yaml


HERE = Path(__file__).resolve().parent
INVENTORY = HERE.parent / "proxmox/pve/vm-autostart.tsv"
VIP = "172.29.233.10"
TALOS = "v1.14.9"
K8S = "1.35.12"


def doc(kind, **values):
    return {"apiVersion": "v1alpha1", "kind": kind, **values}


def run(*args):
    subprocess.run(["talosctl", *map(str, args)], check=True)


def configure(base, vm, name):
    private = f"172.29.233.{vm - 89}"
    documents = [d for d in yaml.safe_load_all(base) if d.get("kind") not in {
        "UnattendedInstallConfig", "KubeFlannelCNIConfig", "KubeProxyConfig",
        "DiscoveryServiceConfig", "DiscoveryIdentityConfig", "HostnameConfig",
    }]
    root = documents[0]
    root["machine"]["certSANs"] = [private]
    root["cluster"]["etcd"]["advertisedSubnets"] = [private + "/32"]
    by_kind = {d.get("kind"): d for d in documents}
    by_kind["KubeletConfig"]["config"]["serverTLSBootstrap"] = True
    node = by_kind["KubeNodeConfig"]
    node["nodeIP"] = {"validSubnets": [private + "/32"]}
    node["labels"].pop("node.kubernetes.io/exclude-from-external-load-balancers", None)
    node.pop("taints", None)
    if vm == 101:
        node["labels"]["lab.k8s-gitops/avx"] = "true"
    by_kind["KubeAPIServerConfig"]["certExtraSANs"] = [VIP, "127.0.0.1", private]
    by_kind["KubeAPIServerConfig"]["extraArgs"] = {"advertise-address": private}
    for idx, alias in enumerate(("lan", "backend")):
        mac = f"02:29:23:30:0{idx}:{vm - 100:02d}"
        documents.append(doc("LinkAliasConfig", name=alias,
                             selector={"match": f'mac(link.permanent_addr) == "{mac}"'}))
    documents += [
        doc("KubeProxyConfig", enabled=False),
        doc("HostnameConfig", hostname=name),
        doc("LinkConfig", name="lan", up=True),
        doc("DHCPv4Config", name="lan", clientIdentifier="mac"),
        doc("LinkConfig", name="backend", up=True, addresses=[{"address": private + "/24"}]),
        doc("Layer2VIPConfig", name=VIP, link="backend"),
        doc("KernelModuleConfig", name="iscsi_tcp"),
        doc("UserVolumeConfig", name="longhorn", volumeType="partition",
            provisioning={"diskSelector": {"match": f'disk.serial == "LABDATA{vm}" && !system_disk'},
                          "minSize": "190GiB"},
            filesystem={"type": "xfs"}),
    ]
    for label, protocol, ports in [
        ("control", "tcp", [2379, 2380, 6443, 10250, 50000, 50001]),
        ("overlay", "udp", [8472]),
    ]:
        documents.append(doc("NetworkRuleConfig", name=label,
                             portSelector={"ports": ports, "protocol": protocol},
                             ingress=[{"subnet": subnet} for subnet in
                                      ("172.29.233.0/24", "10.244.0.0/16", "127.0.0.0/8")]))
    return yaml.safe_dump_all(documents, sort_keys=False, width=4096)


def render(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    secrets = directory / "secrets.yaml"
    if not secrets.exists():
        if any(directory.iterdir()):
            raise ValueError("Missing Talos identity in a non-empty state directory")
        run("gen", "secrets", "-o", secrets)
    with tempfile.TemporaryDirectory(dir=directory) as scratch:
        run("gen", "config", "cloudlab", f"https://{VIP}:6443", "--with-secrets", secrets,
            "--kubernetes-version", K8S, "--talos-version", TALOS, "--with-docs=false",
            "--with-examples=false", "--output-types", "controlplane,talosconfig", "-o", scratch)
        base = (Path(scratch) / "controlplane.yaml").read_text()
        for line in INVENTORY.read_text().splitlines():
            vm, name, _ = line.split()
            folder = directory / vm
            folder.mkdir(exist_ok=True)
            candidate = Path(scratch) / vm
            candidate.write_text(configure(base, int(vm), name))
            run("validate", "--strict", "--mode", "cloud", "--config", candidate)
            candidate.replace(folder / "user-data")
            (folder / "meta-data").write_text(f"instance-id: {name}\nlocal-hostname: {name}\n")
            (folder / "network-config").write_text("version: 1\nconfig: []\n")
        (Path(scratch) / "talosconfig").replace(directory / "talosconfig")


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    render(cli.parse_args().directory)
