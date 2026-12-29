# k8s-gitops

GitOps configuration and operating guides for k8s-gitops on Proxmox.
The replacement target uses three Talos VMs with embedded etcd and Cilium. Flux reconciles the cluster,
Traefik handles Gateway API routing, and Longhorn stores workload data on
dedicated VM disks.

## Rebuild checklist

**Keep the legacy k3s branch `redesign/proxmox` separate.**
Use this checkout only for a fresh Talos installation. Bare `make` runs live
provisioning. Start with the [operator checklist](docs/index.md).

| When | Read | Run from the workstation |
| --- | --- | --- |
| Before the outage | [Workstation and credentials](docs/prepare.md) | `make credentials`, `make preview`, `make validate` |
| With an existing encrypted seed | [Recovery decisions](docs/recovery.md) | `make check-backup` reads COS without contacting the source cluster |
| Before erasing the disk | [Final export](docs/recovery.md#final-export) | `make plan`, then `make backup` while the source is accessible. Preserve the snapshot ID |
| Router and host setup | [R28S and PVE](docs/network.md) | `make router` prints the configuration. After installation run `make setup-ssh`, then `make doctor` |
| Fresh deployment | [Install and verify](docs/install.md) | `make plan`, `make up`, `make verify` |
| After stopping old writers | [Activation](docs/install.md#activate-once) | `make activate OLD_OFFLINE=1` |
| After cutover | [Application owners](docs/services.md) | Check alerts, SSO, fresh uploads and the first scheduled backup |

If a step fails, see [troubleshooting](docs/troubleshoot.md) before retrying.
For exact environment variables and reference names see the
[Ansible runbook](infrastructure/ansible/README.md) and [Terraform ownership](infrastructure/terraform/cloudflare/README.md).

### Keep an offline copy

With MkDocs Material, PyYAML and Python Markdown available, run
`make handbook`. Save `site/k8s-gitops.html` on the workstation before the
network changes. It contains all eight pages, local navigation and print
styles. It needs no web server or external assets.

## Architecture

| Layer | Configuration |
| --- | --- |
| Operator | Ansible runs guarded PVE, NoCloud, Talos and recovery stages. Terraform owns Cloudflare resources with locked COS state. |
| [Proxmox](infrastructure/proxmox/) | VMs 100, 101, and 102, each with 4 vCPUs, 8 GiB of RAM, and a 200 GiB data disk |
| Networking | Management and LAN access over DHCP on `vmbr0`. Node and etcd traffic on `vmbr1` at `172.29.233.0/24`. |
| [Talos](infrastructure/talos/) | Machine configuration, NoCloud media inputs, system extensions and Cilium bootstrap |
| [Kubernetes](kubernetes/) | Flux bootstrap in [`kubernetes/flux/bootstrap/`](kubernetes/flux/bootstrap/), reconciliation root in [`kubernetes/flux/kustomizations/`](kubernetes/flux/kustomizations/), and [apps](kubernetes/apps/) |
| Storage | Longhorn with one replica per volume. Kuma and MongoDB application backups go to Tencent COS via restic. |
| Routing | LAN HTTPS through the Cilium VIP 192.168.2.200 and Traefik. HTTP diagnostics on port 30080. Public access through the existing Cloudflare Tunnel. |

The installation pins Talos v1.14.9, Kubernetes v1.35.12, Cilium
1.20.6 with Hubble Relay and Flux v2.10.2.

## Rebuild k8s-gitops

Use the [fresh PVE rebuild guide](infrastructure/proxmox/rebuild/README.md) to prepare a
recovery seed and bring up the host, VMs, cluster, and applications with
one command after installing Proxmox VE.

## Operate k8s-gitops

- [PVE host inventory and VM autostart](infrastructure/proxmox/pve/README.md)
- [Proxmox setup and LAN moves](infrastructure/proxmox/README.md), including the R28S LAN at `192.168.2.0/24`
- [Three-node Talos and Longhorn guide](infrastructure/talos/README.md)
- [Secrets and backups](kubernetes/operations.md)
- [Application recovery and public cutover record](kubernetes/migration.md)
- [Application inventory and retention decisions](kubernetes/application-inventory.md)

The cluster runs Homepage, whoami, Uptime Kuma, Health Auto Export with
MongoDB, and Grafana, Prometheus, and Alertmanager. n8n starts with a fresh volume and [private owner setup](kubernetes/operations.md#private-n8n-setup).

## Development environment

Start from a clean checkout with Git and Nix (flakes enabled). The
[locked tools](nix/README.md) support macOS and Linux on ARM64 and x86-64.
Use the same entry points as CI without a PVE host or cloud credentials.

```sh
make tools
make help
make check
```

For a single command use `nix develop --no-update-lock-file -c make check`.
For documentation alone use `nix develop --no-update-lock-file -c make handbook`.
Install 1Password CLI separately before live operations. Never run bare
`make` for validation. It still defaults to `make up`.

For an optional isolated test of the actual x86 image, see the [Talos boot rehearsal](docs/prepare.md#optional-isolated-boot-rehearsal).

The validator renders the Flux tree and platform charts and checks the
Kubernetes schemas, Gateway wiring, and storage settings. The
[Proxmox guide](infrastructure/proxmox/README.md) describes checks against the deployed cluster.

The Fedora, Kubespray, Argo CD, and Rook Ceph implementation is available
under the [legacy archive tag](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd).
