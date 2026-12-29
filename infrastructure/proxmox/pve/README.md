# PVE inventory and autostart

The single 32 GiB host allocates 24 GiB to three guests. Leave the
balance for PVE, ZFS, firmware and QEMU. Each guest has 4 vCPUs with
host CPU passthrough, 8192 MiB fixed RAM, a 32 GiB OS disk and a
200 GiB Longhorn disk. VM 101 carries the MongoDB AVX placement label.
Use scsi0 for the system image and virtio0 (VirtIO Block) for data.
Talos must see the serial in the Disk resource before provisioning.
A SCSI by-id symlink alone cannot satisfy that selector. The bootstrap
requires a mounted XFS volume at /var/mnt/longhorn. Both disks use local-zfs. No template VM is required.

Reserve the following MAC addresses on R28S before the first boot.

| ID | Name | vmbr0 MAC | DHCP lease | vmbr1 address | Data serial | Order |
| --- | --- | --- | --- | --- | --- | --- |
| 100 | talos-100 | 02:29:23:30:00:00 | 192.168.2.100 | 172.29.233.11 | LABDATA100 | 1 |
| 101 | talos-101 | 02:29:23:30:00:01 | 192.168.2.101 | 172.29.233.12 | LABDATA101 | 2 |
| 102 | talos-102 | 02:29:23:30:00:02 | 192.168.2.102 | 172.29.233.13 | LABDATA102 | 3 |

The second NIC uses the same last byte and a penultimate byte of 01.
[vm-autostart.tsv](vm-autostart.tsv) drives provisioning and startup
order. Run `sh infrastructure/proxmox/pve/vm-autostart.sh` from the checkout on PVE for a
read-only check. The rebuild invokes `--apply` only for the matching guests.

PVE attaches a per-node NoCloud ISO. It contains sensitive machine
configuration, including cluster credentials. Limit VM console, disk,
ISO storage and backup access to trusted administrators. Do not clone or
redistribute the media. Preserve it with the protected host configuration.
