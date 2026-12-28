# Proxmox lab

This three-server lab uses Ubuntu 24.04, k3s v1.35.12+k3s1, and Flux v2.10.2.
Flux reads the public k8s-gitops repository over HTTPS. Its source is
`redesign/proxmox` and its reconciliation root is `proxmox/cluster`.
Flux reconciles Gateway API CRDs before Traefik and installs Longhorn before
the smoke app. See the [three-node operation guide](three-node.md) for the
private network, embedded etcd, and storage migration.
See the [Proxmox transition](../docs/reference/proxmox-redesign.md) for the
deployment history. The [operations guide](operations.md) covers Secrets
and the scheduled application backups.
See the [PVE host inventory](pve/README.md) for VM hardware, bridges, and
boot order.

## Validate locally

Run `./scripts/validate-proxmox.sh` from the repository root. The script
requires Flux, kubectl, Helm, Mike Farah's yq, kubeconform, PyYAML and jsonschema. It renders
the Flux tree and Traefik chart and checks the built-in Kubernetes resource
schemas and the route, NodePort, and storage wiring.

## Rebuild on fresh PVE

Use the [one-command rebuild](rebuild/README.md) for a new host. The individual
procedures below also cover manual inspection and repairs.

## Prepare a guest

Find the current management address in the router's DHCP leases. On the PVE
node, check `pveversion`, `qm list`, `qm config 9000`, `pvesm status --storage local-zfs`,
and `zpool status -x`. Confirm available memory, ZFS capacity, the template,
and a free VM ID. Full-clone template 9000 with 4 vCPUs and 8 GiB RAM. Add a
dedicated virtual disk on local-zfs, sized according to available capacity and
the selected workloads. Configure your SSH public key before first boot.
Use a DHCP reservation for the new guest if a stable address is needed.
Install `qemu-guest-agent` in the guest and enable the QEMU Guest Agent
option in Proxmox before the next cold start to query the guest's lease
from the host.

On the guest, verify the disk with `lsblk -o NAME,PATH,SIZE,TYPE,SERIAL,FSTYPE,MOUNTPOINTS`.
Match the new disk to the Proxmox attachment and confirm it is empty before
formatting it as ext4. Mount it at `/data` via its filesystem UUID in
`/etc/fstab`. Run `sudo findmnt --verify`, reboot, and confirm the mounted
UUID with `findmnt --mountpoint /data -o TARGET,SOURCE,FSTYPE,UUID`.
The guest uses DHCP on the bridged interface, `eth0`. Install the
firewall files below before starting k3s. The firewall admits SSH and
TCP 30080 from the current connected IPv4 prefix and refreshes that
prefix after a lease change. Access to the Kubernetes API uses SSH
forwarding. Leave public forwarding disabled.

## Install k3s

Copy the files in [host](host/) to the guest. Run the following from
their directory on the guest to enable the firewall.

```sh
sudo nft -c -f lan.nft &&
  sudo install -m 0644 lan.nft /etc/k8s-gitops-lan.nft &&
  sudo install -m 0755 refresh-lan.sh /usr/local/sbin/k8s-gitops-refresh-lan &&
  sudo install -m 0644 k8s-gitops-lan.service k8s-gitops-lan-refresh.service \
    k8s-gitops-lan-refresh.timer /etc/systemd/system/ &&
  sudo systemctl daemon-reload &&
  sudo systemctl enable --now k8s-gitops-lan.service k8s-gitops-lan-refresh.timer
```

With `/data` mounted, install k3s from the same directory.

```sh
mountpoint -q /data &&
  sudo install -d /etc/rancher/k3s /etc/systemd/system/k3s.service.d /data/k3s/storage &&
  sudo install -m 0600 k3s.yaml /etc/rancher/k3s/config.yaml &&
  sudo install -m 0644 data-mount.conf lan-dependency.conf /etc/systemd/system/k3s.service.d/ &&
  curl -fsSL https://get.k3s.io -o /tmp/install-proxmox-k3s.sh &&
  sudo env INSTALL_K3S_VERSION=v1.35.12+k3s1 sh /tmp/install-proxmox-k3s.sh server
```

Store a mode-0600 copy of the guest's `/etc/rancher/k3s/k3s.yaml` outside
Git. On the management workstation, set the kubeconfig's server to
`https://127.0.0.1:16443` and forward that port to the guest.

```sh
ssh -NT -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:16443:127.0.0.1:6443 ubuntu@"$LAB_IP"
```

## Start Flux

Publish the validated branch before creating the sync objects. Compare the
remote branch SHA with the tested local revision. Run the following from
the repository root with `LAB_KUBECONFIG` set to the separate kubeconfig
and check that the node is the expected lab guest.

```sh
kubectl --kubeconfig "$LAB_KUBECONFIG" get nodes -o wide
flux check --pre --kubeconfig "$LAB_KUBECONFIG"
flux install --version=v2.10.2 --kubeconfig "$LAB_KUBECONFIG"
kubectl --kubeconfig "$LAB_KUBECONFIG" apply -k proxmox/sync
flux --kubeconfig "$LAB_KUBECONFIG" get sources git
flux --kubeconfig "$LAB_KUBECONFIG" get kustomizations
flux --kubeconfig "$LAB_KUBECONFIG" get helmreleases -A
```

## Outbound connectivity

The lab guests are VMs 100, 101, and 102. Each has 4 vCPUs, 8 GiB of RAM,
a 32 GiB system disk, and a separate 200 GiB data disk on local-zfs.
k3s requires the mount and the guest firewall service at startup.

Direct downloads from the guest timed out during setup. The k3s binary and
airgap image bundle were verified against the release checksums and transferred
from the management workstation. Flux, Traefik, and smoke images were loaded
into containerd from the workstation.

The original `redesign/proxmox` deployment uses an HTTP proxy over an SSH
reverse forward. VM 100's systemd socket listens at `172.29.233.11:17898` on the
private network and forwards to its loopback port 17897. The guest firewall
blocks connections to it from the DHCP-facing interface. For a replacement guest that needs
this setup, install the socket and service from [host](host/), with the
firewall active, then enable the socket.

```sh
sudo install -m 0644 k8s-gitops-egress.socket k8s-gitops-egress.service /etc/systemd/system/ &&
  sudo install -d /etc/systemd/system/k8s-gitops-egress.socket.d &&
  sudo install -m 0644 cluster/egress-private.conf /etc/systemd/system/k8s-gitops-egress.socket.d/ &&
  sudo systemctl daemon-reload &&
  sudo systemctl enable --now k8s-gitops-egress.socket
```

Set `WORKSTATION_PROXY_PORT` to the local port of an active HTTP proxy,
then restore the forward after a guest reboot or SSH disconnect.

```sh
ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 \
  -R "127.0.0.1:17897:127.0.0.1:$WORKSTATION_PROXY_PORT" ubuntu@"$LAB_IP"
```

With the SSH forward running, configure the Flux controllers that fetch
external artifacts.

```sh
kubectl --kubeconfig "$LAB_KUBECONFIG" -n flux-system set env \
  deployment/source-controller deployment/kustomize-controller \
  HTTPS_PROXY=http://172.29.233.11:17898 HTTP_PROXY=http://172.29.233.11:17898 \
  NO_PROXY=localhost,127.0.0.1,10.42.0.0/16,10.43.0.0/16,172.29.233.0/24,.svc,.cluster.local,.cluster.local.,kubernetes
```

Reconciliation needs this connection while the older deployment uses the
workstation proxy. A fresh rebuild uses the site's direct outbound access.

## Move to another LAN

For the R28S, configure the LAN as `192.168.2.0/24` with router address
`192.168.2.1` and DHCP enabled. PVE on `vmbr0` and each guest's `eth0` get
their management address, gateway, and DNS from that LAN. If you want
predictable management addresses, reserve leases using the management MACs
shown by `ip link show vmbr0` on PVE and `qm config <id>` for guest `net0`.
Choose addresses available on the R28S.

The k3s node addresses and etcd peers stay on `vmbr1` (`172.29.233.0/24`).
The Pod and Service ranges are `10.42.0.0/16` and `10.43.0.0/16`.
Check that none of these ranges overlap a LAN, VPN, or other routed subnet
at the destination. Public hostnames use the existing Cloudflare Tunnel.

1. Shut down the lab guests before moving the Proxmox host. After connecting
   PVE to the R28S LAN, find its lease in the router. Have the PVE console
   available in case the old management address is unreachable. Verify all
   three guests have autostarted; start any stopped guests from PVE so etcd
   can regain quorum.
2. Find the guest leases in the router or run
   `qm guest cmd 100 network-get-interfaces` on PVE for VMs 100, 101, and
   102. On each guest, run the read-only check with a copy of
   [check-lan.sh](host/check-lan.sh):

   ```sh
   sudo sh check-lan.sh 192.168.2.0/24 192.168.2.1
   ```

   The check verifies the connected route, default gateway, and firewall
   allowlist. If DHCP has just renewed, let the firewall refresh timer run
   and repeat the check. Use the PVE guest console if SSH is unavailable.
3. Set `LAB_IP` to the new VM 100 lease and reopen the [SSH API forward](#install-k3s).
   The kubeconfig keeps `https://127.0.0.1:16443`. If Flux or a workload still
   uses the workstation proxy, reopen the [reverse forward](#outbound-connectivity)
   to VM 100 at its new lease. This applies even if direct internet access on
   the new LAN works, because those workloads have explicit proxy settings.
4. Check all three nodes are `Ready` with their private InternalIPs and
   verify Flux, the LAN smoke route, and the public Tunnel. Compare the
   smoke route's persistent ID with its pre-move value if recorded.

   ```sh
   kubectl --kubeconfig "$LAB_KUBECONFIG" get nodes -o wide
   flux --kubeconfig "$LAB_KUBECONFIG" get sources git
   flux --kubeconfig "$LAB_KUBECONFIG" get kustomizations
   curl -fsS "http://$LAB_IP:30080/id"
   curl -fsS https://whoami.fullstackjam.com/
   ```

   On VM 100, use `systemctl list-timers cloudlab-backup.timer` to confirm the
   next scheduled backup. After it runs, check `journalctl -u cloudlab-backup.service`
   for the result.

## Accept the initial lab

From the management LAN, with `LAB_IP` set to the guest lease, run the
following when Flux and the HelmRelease are ready.

```sh
kubectl --kubeconfig "$LAB_KUBECONFIG" -n proxmox-lab get gateway,httproute,pvc
before=$(curl -fsS "http://$LAB_IP:30080/id") &&
  test -n "$before" &&
  kubectl --kubeconfig "$LAB_KUBECONFIG" -n proxmox-lab rollout restart deployment/smoke &&
  kubectl --kubeconfig "$LAB_KUBECONFIG" -n proxmox-lab rollout status deployment/smoke --timeout=180s &&
  after=$(curl -fsS "http://$LAB_IP:30080/id") &&
  test "$before" = "$after"
```

Record the Flux revision, Gateway and HTTPRoute conditions, and the bound PV.
After a guest reboot, verify the same data-disk UUID and request the same
`/id` again. Add stateful services only after these checks and validate each
service's backup and restore before accepting writes.
