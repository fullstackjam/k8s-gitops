# Jam's CloudLab

The rebuild targets three Proxmox guests with Talos, Cilium and embedded etcd. Flux
reconciles the platform and applications. Traefik handles LAN and public
Tunnel traffic, and Longhorn uses one replica per workload volume.

## Operating guides

- [One-command rebuild after installing PVE](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/rebuild/README.md)
- [PVE host inventory and VM autostart](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/pve/README.md)
- [Proxmox setup and moving to another LAN](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/README.md)
- [Three-node Talos and Longhorn](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/three-node.md)
- [Secrets and backups](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/operations.md)
- [CloudLab recovery and cutover](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/cloudlab-migration.md)
- [Application inventory and retention decisions](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/application-inventory.md)

## Archive

See the [Proxmox transition](reference/proxmox-redesign.md) for the
deployment history and the link to the original Fedora, Kubespray,
and Argo CD configuration and documentation.
