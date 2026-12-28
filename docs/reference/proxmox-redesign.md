# Proxmox lab deployment handoff

The legacy baseline is the annotated Git tag `archive/legacy-argocd` at `f5c8a1a`. It captures the Fedora, Kubespray, and Argo CD setup before the redesign.

## Approved deployment scope

Deploy a separate local lab on Proxmox, using the single-node k3s and Flux architecture from [CloudLab](https://github.com/fullstackjam/cloudlab). Use this repository, [k8s-gitops](https://github.com/fullstackjam/k8s-gitops), as the Flux source of truth. Build from the `redesign/proxmox` branch. Keep the existing CloudLab deployment, credentials, public routing, backups, and data out of this deployment. Initial access is limited to the local network.

## Verified starting point

- The PVE node is `pve`, running Proxmox VE 9.3.1. The management bridge `vmbr0` uses DHCP and is connected to `nic0`. Find the current address in the router's lease table.
- Template `9000` (`ubuntu-2404-cloudinit`) is ready. It uses Ubuntu 24.04 amd64, VirtIO on `vmbr0`, DHCP, and a 32 GiB system disk on `local-zfs`. The template has no SSH key. Set an operator public key on the new VM before booting it.
- VM `9010` is the template verification clone. It booted Ubuntu 24.04.5 LTS, obtained a DHCP address, and accepted an SSH key for `ubuntu`. Create a separate VM for the cluster.
- `local-zfs` was online and the ZFS pools reported healthy. Confirm free capacity before allocating a new guest and data disk.

## Implementation sequence

1. Full-clone template `9000` to a free VM ID. Start with 4 vCPUs and 8 GiB RAM for the base platform. Add a separate virtual disk on `local-zfs` sized for the selected workloads. Verify the new disk's identity before formatting it. Mount it at `/data` by UUID and verify that mount before starting k3s.
2. Set up single-node k3s using the [CloudLab bootstrap guide](https://github.com/fullstackjam/cloudlab/blob/main/docs/bootstrap.md) as a reference. Use this repository's own Flux sync path and bootstrap identity. Scope API and SSH access to the management LAN. Keep the kubeconfig outside Git and use an explicit kubeconfig for every live command.
3. Build this repository's Flux configuration on `redesign/proxmox`. Keep lab-specific settings in a dedicated sync path. Install Gateway API CRDs before the gateway controller, then platform services and apps. Generate lab-only credentials and an age identity if SOPS decryption is needed. Keep plaintext credentials and the age private key outside Git.
4. Start with a local Traefik Gateway API route and one smoke-test app. Prove routing and storage before adding stateful services. Use the inventory below to select and migrate workloads in dependency order. Use fresh data for the first deployment.
5. Add render and validation commands for the new manifests using [CloudLab's validation setup](https://github.com/fullstackjam/cloudlab/blob/main/scripts/validate.sh) as a reference. Validate the exact revision Flux will watch. The legacy Makefile targets are tied to the archived bare-metal deployment.
6. Push the reviewed deployment branch when authorized, bootstrap Flux against the lab VM, and record the synced revision and live results. Verify the isolated route and stateful workload behavior before declaring the setup complete.

## Legacy inventory

| Legacy area | Proposed treatment |
| --- | --- |
| PXE, Fedora, Kubespray, and Cilium setup | Review network policy requirements and use the k3s guest as the initial target. |
| Argo CD and the discovery ApplicationSet | Translate the selected application definitions to Kubernetes manifests or Flux Helm releases. Review Argo workflow and rollout integrations individually. |
| Rook Ceph | Use the VM data disk for single-node persistent volumes. Identify and export any data that still lives in Ceph before moving stateful workloads. |
| Ingress controllers, external-dns, and Cloudflare Tunnel | Use Traefik Gateway API for local routing. Review DNS, domain ownership, and tunnel config separately before public access. |
| External Secrets, global secrets, and identity providers | Inventory credentials and consumers. Use SOPS and age for Git-managed secrets. Verify whether any selected services still depend on Dex or Kanidm. |
| Grafana, Prometheus, Loki, and Uptime Kuma | Reuse CloudLab's monitoring configuration as the starting point. Inventory dashboards, alerts, and monitored targets before moving existing data. |
| Gitea, Woodpecker, Harbor, and Zot | Inventory repositories, build integrations, and registry data. Choose a registry and migrate dependent services in order. |
| Excalidraw and Speedtest | Port and verify their charts and resource settings after the base platform is ready. |

## Acceptance checks

1. Confirm the VM boots, gets a lease, accepts SSH keys, and mounts its data disk after restart.
2. Confirm Kubernetes and Flux are healthy and reconciling the intended Git revision. Check that persistent volumes bind and that a test workload retains its data after restart.
3. Verify each selected service from its actual client entry point. For stateful services, test backup and restore before accepting writes.
4. Verify the isolated deployment before considering any public routing or existing service cutover.

At handoff, the archive tag and PVE template exist. Cluster provisioning, Flux bootstrap, and live application checks are pending.
