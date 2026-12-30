# Architecture and history

## One host, three schedulable control planes

Each VM uses 4 host CPU cores, 8 GiB fixed RAM, 32 GiB system storage
and a 200 GiB Longhorn data disk. The guests reserve 24 GiB of a 32 GiB
host. The remainder covers PVE, ZFS, QEMU and firmware overhead.
VM 101 hosts the AVX-dependent MongoDB workload. Startup order is 100,
101, 102. Enable firmware power recovery separately.

| Owner | Responsibility | Durable record |
| --- | --- | --- |
| R28S | LAN gateway, DHCP reservations and WireGuard | Router export and reviewed address plan |
| Terraform | Read existing origin records, adopt Tunnel, provision two account tokens | Private versioned COS state |
| Ansible | Verify the host and revision, run the PVE stages and transfer selected inputs | Repository and encrypted operator seed |
| PVE | Private bridge, ordered VM startup, guest disks and scheduled application backups | Host configuration, protected NoCloud media and rebuild directory |
| Talos | Machine identity, embedded etcd, Kubernetes, XFS user volumes | Off-host identity and etcd recovery copies |
| Cilium | Pod networking, kube-proxy replacement, L2 ingress VIP and Hubble Relay | Bootstrap configuration and Flux policies |
| Flux | Storage, controllers, identity, applications and monitoring | Selected Git branch under kubernetes/flux/kustomizations |
| DNSControl | Five existing public records | Separate DNS repository |

LAN clients reach Traefik over vmbr0. Kubernetes API, etcd and node
addresses use the isolated vmbr1 bridge. The R28S does not need routes to
the private 172.29.233.0/24, Pod 10.244.0.0/16 or Service 10.96.0.0/12
networks. Avoid overlap with VPNs. Changing the outer subnet requires
updating DHCP, DNS, Cilium pool, node address checks and workstation
assumptions. See the [network plan](../network.md).

A moving API VIP can survive one guest outage while quorum holds. It cannot
survive a physical host failure. Longhorn uses a single replica per volume.
Guest maintenance can interrupt workloads. Keep application backups,
etcd snapshots and machine identity separate.

## Which generation is running?

| Generation | Status |
| --- | --- |
| Fedora, Kubespray, Argo CD and Rook Ceph | [Historical archive](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd) |
| Tencent Cloud host | Original source retired. Never start it as a second writer |
| Proxmox k3s | [Existing deployment branch](https://github.com/fullstackjam/k8s-gitops/tree/redesign/proxmox). Use its own tools for maintenance |
| Proxmox Talos | Fresh replacement workflow in this guide. No in-place conversion |

The previous migration restored Kuma and MongoDB, transferred the Tunnel
and started n8n with fresh storage. Historical snapshot IDs are not the
recovery point for this rebuild. Start with the [current checklist](../index.md).
