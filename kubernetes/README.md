# Kubernetes

Flux installs the cluster services from this directory. Start with the
[application inventory](application-inventory.md) for service choices and
the [operations guide](operations.md) for credentials and backups.

| Directory | Purpose |
| --- | --- |
| [sync](sync/) | Git source and root Kustomization for fresh installations |
| [cluster](cluster/) | Component paths, health checks and reconciliation order |
| [components](components/) | Kubernetes resources and Helm releases grouped by dependency |
| [migrations](migrations/) | One-time volume migrations outside automatic reconciliation |

Edit [the dependency graph](cluster/reconciliation.yaml) when adding a component.
Existing clusters can still read the same graph through the
[original Flux root](../proxmox/cluster/). Keep its resource names stable.

The [Proxmox rebuild](../proxmox/rebuild/) installs
[Talos and Cilium](../talos/), restores application data and starts Flux.
See the [historical migration record](migration.md) for the original cutover.
