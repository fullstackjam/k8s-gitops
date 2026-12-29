# k8s-gitops

GitOps configuration and operating guides for Jam's CloudLab on Proxmox.
The replacement target uses three Talos VMs with embedded etcd and Cilium. Flux reconciles the cluster,
Traefik handles Gateway API routing, and Longhorn stores workload data on
dedicated VM disks.

## Start here

From the operator workstation, use the [Ansible and Terraform runbook](ansible/README.md).
Check the private 1Password map with `make credentials` and run `make backup` before wiping
the source. Review `make router` output. On a fresh host run `make doctor`,
`make plan`, `make up` and `make verify`. Public activation is a separate step.
The default `make` target is a **live rebuild**. `make validate` runs local checks.
The current deployed branch is unchanged until a separate migration.

## Architecture

| Layer | Configuration |
| --- | --- |
| Operator | Ansible runs guarded PVE, NoCloud, Talos and recovery stages. Terraform owns Cloudflare resources with locked COS state. |
| Proxmox | VMs 100, 101, and 102, each with 4 vCPUs, 8 GiB of RAM, and a 200 GiB data disk |
| Networking | Management and LAN access over DHCP on `vmbr0`. Node and etcd traffic on `vmbr1` at `172.29.233.0/24`. |
| GitOps | Flux bootstrap in [`proxmox/sync/`](proxmox/sync/), reconciliation root in [`proxmox/cluster/`](proxmox/cluster/), and workloads in [`proxmox/components/`](proxmox/components/) |
| Storage | Longhorn with one replica per volume. Kuma and MongoDB application backups go to Tencent COS via restic. |
| Routing | LAN HTTPS through the Cilium VIP 192.168.2.200 and Traefik. HTTP diagnostics on port 30080. Public access through the CloudLab Cloudflare Tunnel. |

The existing k3s Flux source stays on `redesign/proxmox`. This branch
targets fresh PVE installations only. Never point the old cluster at this
tree. The installation pins Talos v1.14.9, Kubernetes v1.35.12, Cilium
1.20.6 with Hubble Relay and Flux v2.10.2.

## Rebuild CloudLab

Use the [fresh PVE rebuild guide](proxmox/rebuild/README.md) to prepare a
recovery seed and bring up the host, VMs, cluster, and applications with
one command after installing Proxmox VE.

## Operate CloudLab

- [PVE host inventory and VM autostart](proxmox/pve/README.md)
- [Proxmox setup and LAN moves](proxmox/README.md), including the R28S LAN at `192.168.2.0/24`
- [Three-node Talos and Longhorn guide](proxmox/three-node.md)
- [Secrets and backups](proxmox/operations.md)
- [CloudLab recovery and public cutover record](proxmox/cloudlab-migration.md)
- [Application inventory and retention decisions](proxmox/application-inventory.md)

CloudLab includes Homepage, whoami, Uptime Kuma, Health Auto Export with
MongoDB, and Grafana, Prometheus, and Alertmanager. n8n starts with a fresh volume and [private owner setup](proxmox/operations.md#private-n8n-setup).

## Validate a change

Use the Nix shell or equivalent operator tools from the runbook, then run:

```sh
make validate
```

The validator renders the Flux tree and platform charts and checks the
Kubernetes schemas, Gateway wiring, and storage settings. The
[Proxmox guide](proxmox/README.md) describes checks against the deployed cluster.

The Fedora, Kubespray, Argo CD, and Rook Ceph implementation is available
under the [legacy archive tag](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd).
