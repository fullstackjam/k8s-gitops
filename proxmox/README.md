# Proxmox lab

This single-node lab uses Ubuntu 24.04, k3s v1.35.12+k3s1, and Flux v2.10.2.
Flux reads the public k8s-gitops repository over HTTPS. Its source is
`redesign/proxmox` and its reconciliation root is `proxmox/cluster`.
Gateway API CRDs reconcile first, then Traefik, then the storage smoke app.
See the [deployment handoff](../docs/reference/proxmox-redesign.md) for the
legacy inventory and acceptance criteria.

## Validate locally

Run `./scripts/validate-proxmox.sh` from the repository root. The script
requires Flux, kubectl, Helm, Mike Farah's yq, and kubeconform. It renders
the Flux tree and Traefik chart and checks the built-in Kubernetes resource
schemas and the route, NodePort, and storage wiring.

## Prepare a guest

Find the current management address in the router's DHCP leases. On the PVE
node, check `pveversion`, `qm list`, `qm config 9000`, `pvesm status --storage local-zfs`,
and `zpool status -x`. Confirm available memory, ZFS capacity, the template,
and a free VM ID. Full-clone template 9000 with 4 vCPUs and 8 GiB RAM. Add a
dedicated virtual disk on local-zfs, sized according to available capacity and
the selected workloads. Configure your SSH public key before first boot.
Use a DHCP reservation for the new guest if a stable address is needed.

On the guest, verify the disk with `lsblk -o NAME,PATH,SIZE,TYPE,SERIAL,FSTYPE,MOUNTPOINTS`.
Match the new disk to the Proxmox attachment and confirm it is empty before
formatting it as ext4. Mount it at `/data` via its filesystem UUID in
`/etc/fstab`. Run `sudo findmnt --verify`, reboot, and confirm the mounted
UUID with `findmnt --mountpoint /data -o TARGET,SOURCE,FSTYPE,UUID`.
Limit inbound SSH, Kubernetes API and TCP 30080 to the management LAN
using the guest's network firewall rules. Leave public forwarding disabled.

## Install k3s

Copy the files in [host](host/) to the guest. With `/data` mounted, run
the following from their directory on the guest.

```sh
mountpoint -q /data &&
  sudo install -d /etc/rancher/k3s /etc/systemd/system/k3s.service.d /data/k3s/storage &&
  sudo install -m 0600 k3s.yaml /etc/rancher/k3s/config.yaml &&
  sudo install -m 0644 data-mount.conf /etc/systemd/system/k3s.service.d/data-mount.conf &&
  curl -fsSL https://get.k3s.io -o /tmp/install-proxmox-k3s.sh &&
  sudo env INSTALL_K3S_VERSION=v1.35.12+k3s1 sh /tmp/install-proxmox-k3s.sh server
```

Store a mode-0600 copy of the guest's `/etc/rancher/k3s/k3s.yaml` outside
Git. Its default endpoint is `https://127.0.0.1:6443`. Forward that port
with `ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:6443:127.0.0.1:6443
ubuntu@"$LAB_IP"` from the management machine.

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
