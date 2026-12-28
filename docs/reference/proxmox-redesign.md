# Proxmox transition

The original Fedora, Kubespray, Argo CD, and Rook Ceph implementation is
archived, including its [installation and reference guides](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd/docs).
The annotated tag [`archive/legacy-argocd`](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd)
points to `f5c8a1a`.

The Proxmox deployment started as a LAN-only k3s lab on
[`redesign/proxmox`](https://github.com/fullstackjam/k8s-gitops/tree/redesign/proxmox).
It expanded to three k3s servers with embedded etcd and moved persistent
claims to Longhorn. CloudLab application data was restored from COS,
the Cloudflare Tunnel moved to Proxmox, and the original cloud guest
was powered off. n8n subsequently started with fresh storage and no imported data.

See the [migration record](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/proxmox/cloudlab-migration.md)
for backup snapshot IDs and cutover verification.

## Replacement target

The next installation uses three Talos control-plane guests, Cilium with
Hubble and a private API VIP. The new workflow targets fresh PVE hosts.
The k3s source branch and cluster stay independent. Follow the
[operator guide](https://github.com/fullstackjam/k8s-gitops/blob/HEAD/ansible/README.md)
before attempting a replacement.
