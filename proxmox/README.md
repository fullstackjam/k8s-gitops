# CloudLab on Talos

This is a fresh-install target. The existing [k3s deployment](https://github.com/fullstackjam/k8s-gitops/tree/redesign/proxmox/proxmox)
retains its own bootstrap files and Flux source. Do not apply this tree to it.
Use the [workstation runbook](../ansible/README.md) and [COS recovery guide](rebuild/README.md).

## Network plan

Use a standalone Proxmox VE host with `local-zfs` and standard local ISO
storage at `/var/lib/vz/template/iso`. Install PVE as `pve` on vmbr0.
Ansible reaches PVE over SSH. The Talos guests have no SSH service.
Talos requests DHCP on net0 and selects its private net1 by MAC.
The API, etcd and Kubernetes node addresses stay on the private bridge.

| Target | Address | Function |
| --- | --- | --- |
| R28S | 192.168.2.1 | LAN gateway and DNS |
| PVE | 192.168.2.10 | Suggested management address |
| Talos VMs | 192.168.2.100–102 | R28S reservations in the [inventory](pve/README.md) |
| Traefik | 192.168.2.200 | Cilium L2 LoadBalancer IP for HTTPS |
| PVE vmbr1 | 172.29.233.1 | Host access, no uplink or gateway |
| Kubernetes API | 172.29.233.10 | Talos control-plane VIP on port 6443 |
| Talos nodes | 172.29.233.11–13 | Talos API on port 50000, etcd and overlay |

Keep the VIP outside the DHCP pool. Set LAN DNS for draw, speedtest, dex and
ntfy under `lab.fullstackjam.com` to the VIP. Use a separate record for
`auth.lab.fullstackjam.com` pointing to a node on port 30444. Kanidm serves
its own TLS. Keep the router from forwarding administration or NodePort
traffic from the internet. Public application routes use Cloudflare Tunnel.

## Private API access

Verify SSH host identity on the PVE console. On the workstation, set
PVE_HOST to the management address. Keep the first command open.

```sh
ssh -NT -o ExitOnForwardFailure=yes -L 127.0.0.1:16444:172.29.233.10:6443 root@"$PVE_HOST"
```

In another terminal use a separate kubeconfig. This leaves the k3s context
and its port forward unchanged.

```sh
umask 077
export KUBECONFIG="$HOME/.kube/cloudlab-talos.yaml"
ssh root@"$PVE_HOST" cat /var/lib/cloudlab-talos/kubeconfig > "$KUBECONFIG"
kubectl config set-cluster cloudlab --server=https://127.0.0.1:16444
kubectl get nodes -o wide
make smoke-test
```

## Move to another LAN

Keep the private range, Pod CIDR (10.244.0.0/16) and Service CIDR
(10.96.0.0/12) disjoint from the new LAN and VPNs. Update the PVE
management address and router reservations, the Cilium pool in
[lan-ip.yaml](components/bindings/lan-ip.yaml), DNS and the smoke test VIP.
The cluster bootstrap addresses do not depend on R28S leases. Check
[etcd and storage](three-node.md) after the move.
