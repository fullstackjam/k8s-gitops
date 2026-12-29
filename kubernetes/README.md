# Kubernetes

Start with the [application inventory](application-inventory.md) or the
[operations guide](operations.md) for credentials and backups.

| Directory | Purpose |
| --- | --- |
| [system](system/) | Gateway API, ingress, storage, controllers and shared network configuration |
| [platform](platform/) | Kanidm, Dex, ntfy and the public Cloudflare connector |
| [monitoring](monitoring/) | Prometheus, Grafana, Alertmanager, Alloy and Loki |
| [apps](apps/) | Workloads, databases, smoke checks and application network policies |
| [flux/bootstrap](flux/bootstrap/) | Git source and root Kustomization for a fresh installation |
| [flux/kustomizations](flux/kustomizations/) | Reconciliation order and groups of services that deploy together |

Each service has a Kustomize entry point. For example, run
`kubectl kustomize kubernetes/apps/n8n` from the repository root.
To add a service, reference it once in an appropriate group or directly
in the [dependency graph](flux/kustomizations/reconciliation.yaml).
Preserve Flux ownership when moving resources. The existing installation
reads the same graph through [its original root](../proxmox/cluster/).

The [Proxmox rebuild](../infrastructure/proxmox/rebuild/) installs
[Talos and Cilium](../infrastructure/talos/) before Flux starts.
Grafana belongs to [kube-prometheus-stack](monitoring/kube-prometheus-stack/).
See the [historical migration record](migration.md) for the original cutover.
