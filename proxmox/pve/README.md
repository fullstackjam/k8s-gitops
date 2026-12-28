# Proxmox host inventory

CloudLab runs on the standalone Proxmox VE node `pve`. The router assigns
the management address to `vmbr0` using DHCP. Find it in the router's lease
table or at the physical PVE console. The R28S LAN move is documented in the
[guest and cluster guide](../README.md#move-to-another-lan).

| Host resource | Configuration |
| --- | --- |
| `nic0` | Physical uplink for `vmbr0` |
| `vmbr0` | Management and guest LAN, DHCP on PVE, physical port `nic0` |
| `vmbr1` | Isolated bridge for guest node traffic, with no physical port or gateway |
| `local-zfs` | VM system and data disks |
| VM 9000 | Ubuntu 24.04 Cloud-Init template `ubuntu-2404-cloudinit` |

All three guests have 4 vCPUs, 8 GiB fixed memory, a 32 GiB `scsi0` system
disk, and a separate 200 GiB `scsi1` disk on `local-zfs`. Each has a VirtIO
`net0` on `vmbr0` and a VirtIO `net1` on `vmbr1`. The guests mount their
`scsi1` filesystem at `/data` by UUID. VM 101 uses CPU model `x86-64-v3`
for MongoDB's AVX requirement.

| VM ID | Guest | Private address | Data disk serial | Startup order |
| --- | --- | --- | --- | --- |
| 100 | `k8s-gitops-lab` | `172.29.233.11` | `LABDATA100` | 1 |
| 101 | `k8s-gitops-lab-101` | `172.29.233.12` | `LABDATA101` | 2 |
| 102 | `k8s-gitops-lab-102` | `172.29.233.13` | `LABDATA102` | 3 |

## Autostart

All three guests have **Start at boot** enabled. PVE applies the order in
[vm-autostart.tsv](vm-autostart.tsv) at host startup and reverses it at
shutdown. No startup delay is configured, so the etcd peers can boot promptly.
See the [Proxmox VM startup guide](https://github.com/proxmox/pve-docs/blob/master/qm.adoc#automatic-start-and-shutdown-of-virtual-machines).

On `pve`, run from a copy of this directory as root:

```sh
sh vm-autostart.sh --check
sh vm-autostart.sh --apply
```

The default check reports drift and exits nonzero. Apply reconciles the
`onboot` and `startup` options for the named guests. It checks the VM IDs
and names before updating any guest. Run the commands through the PVE console
or a trusted SSH session. Use the PVE console to start stopped VMs immediately.

After an actual host boot, use `qm list` to confirm that all three VMs are
running. Then follow the [cluster and LAN checks](../README.md#move-to-another-lan)
and verify the CloudLab public routes and backup timer.
If the persistent backup timer caught up before Kuma and MongoDB were ready,
check `cloudlab-backup.service` on VM 100 and rerun the job once both
workloads are healthy. See the [backup operating guide](../operations.md#application-backups).
