"""Check invariants on the same NoCloud payloads PVE would attach."""
from pathlib import Path
import sys

import yaml


def require(valid, message):
    if not valid:
        raise SystemExit(message)


root = Path(sys.argv[1])
inventory = Path("infrastructure/proxmox/pve/vm-autostart.tsv").read_text().splitlines()
require(len(inventory) == 3, "Expected three guests")
ca = None
for i, row in enumerate(inventory):
    vm, name, order = row.split()
    require((vm, name, order) == (str(100+i), f"talos-{100+i}", str(i+1)), "Inventory drift")
    private = f"172.29.233.{11+i}"
    path = root / vm / "user-data"
    require(path.stat().st_mode & 0o077 == 0, "Machine configuration must be private")
    docs = list(yaml.safe_load_all(path.read_text()))
    by_kind = {d.get("kind"): d for d in docs}
    machine = docs[0]["machine"]
    if ca is None:
        ca = machine["ca"]["crt"]
    require(machine["type"] == "controlplane" and machine["ca"]["crt"] == ca, "Cluster identity mismatch")
    require(docs[0]["cluster"]["etcd"]["advertisedSubnets"] == [private+"/32"], "Wrong etcd interface")
    require(by_kind["KubeClusterConfig"]["endpoint"] == "https://172.29.233.10:6443", "Wrong API VIP")
    require(by_kind["Layer2VIPConfig"]["link"] == "backend", "API VIP must stay private")
    require(by_kind["HostnameConfig"]["hostname"] == name, "Unexpected hostname")
    node = by_kind["KubeNodeConfig"]
    require(node["nodeIP"]["validSubnets"] == [private+"/32"] and not node.get("taints"), "Unschedulable node")
    require(("lab.k8s-gitops/avx" in node["labels"]) == (vm == "101"), "Mongo placement drift")
    require([d for d in docs if d.get("kind") == "KubeProxyConfig"] ==
            [{"apiVersion": "v1alpha1", "kind": "KubeProxyConfig", "enabled": False}],
            "Talos defaults to kube-proxy unless explicitly disabled")
    require(not {"UnattendedInstallConfig", "KubeFlannelCNIConfig"}.intersection(by_kind),
            "Unexpected installer or conflicting network component")
    links = {d["name"]: d for d in docs if d.get("kind") == "LinkConfig"}
    require(links["backend"]["addresses"] == [{"address": private+"/24"}], "Wrong node address")
    require(by_kind["DHCPv4Config"]["name"] == "lan", "DHCP belongs on vmbr0")
    for idx, alias in enumerate(("lan", "backend")):
        match = next(d for d in docs if d.get("kind") == "LinkAliasConfig" and d["name"] == alias)
        require(f"02:29:23:30:0{idx}:0{i}" in match["selector"]["match"], "Unexpected NIC MAC")
    volume = by_kind["UserVolumeConfig"]
    require(volume["name"] == "longhorn" and volume["provisioning"]["diskSelector"]["match"] ==
            f'disk.serial == "LABDATA{vm}" && !system_disk', "Wrong data disk")
print("Verified three Talos identities, NICs, VIP, scheduling and data disks")
