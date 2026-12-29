# k8s-gitops on Talos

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

Verify the PVE SSH fingerprint and use the dedicated operator forward.

```sh
make kubeconfig
export KUBECONFIG="$(make -s config-home)/talos.yaml"
kubectl get nodes -o wide
make verify
make disconnect
unset KUBECONFIG
```

The wrapper uses 127.0.0.1:16444 for Talos. The old k3s source uses its own
configuration and port 16443. Never substitute one for the other.

## Move to another LAN

Keep the private range, Pod CIDR (10.244.0.0/16) and Service CIDR
(10.96.0.0/12) disjoint from the new LAN and VPNs. Update the PVE
management address and router reservations, the Cilium pool in
[lan-ip.yaml](../kubernetes/components/bindings/lan-ip.yaml), DNS and the smoke test VIP.
The cluster bootstrap addresses do not depend on R28S leases. Check
[etcd and storage](../talos/README.md) after the move.
