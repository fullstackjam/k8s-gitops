# k8s-gitops application decisions

This is the target inventory for three 8 GiB guests. Only selected
workloads belong in the Flux tree. There is no optional application catalog.

## Keep on Proxmox

| Workload | Decision |
| --- | --- |
| Health Auto Export and MongoDB | Keep together. The existing client uploads to the authenticated public ingest route. Preserve the database, ingest URL and client token, and COS backups. |
| Grafana | Keep the health dashboards and their data source. Export any dashboards created through the UI before replacing its volume. |
| Uptime Kuma | Keep the status page and external HTTP checks. Preserve its database and review authenticated monitors and notifications separately when restoring. |
| Prometheus and Alertmanager | Keep cluster, disk, and storage alerts. Stay with the current seven-day, 8 GB Prometheus retention. Test notification delivery and measure memory use once the cluster is reachable before changing the sizing. |
| Smoke check | Keep the LAN-only route as a lightweight check of Traefik and the persisted Longhorn marker after a move or restart. |

Longhorn, Traefik, Cloudflare Tunnel, and Flux are platform dependencies.

## Access and automation

| Workload | Decision |
| --- | --- |
| Homepage | Keep the dashboard as a LAN shortcut. Retire its separate public route once any external bookmarks are updated. |
| whoami | Keep it while checking the Tunnel and the R28S migration. After another public origin check is verified, retire the public whoami route. The LAN endpoint remains available for temporary request tracing. |
| n8n | Start clean on a dedicated Longhorn claim. Use [private setup](operations.md#private-n8n-setup). Do not import legacy workflows or credentials. |

## Selected platform and LAN services

These declarations are for the replacement deployment. For port assignments
and operator steps see the [runbook](../infrastructure/ansible/README.md).

| Group | Workloads |
| --- | --- |
| Cluster | Cilium, Hubble Relay, metrics-server and a kubelet serving certificate approver restricted to the three Talos identities. |
| Controllers | cert-manager handles DNS-01, external-dns publishes labeled services, External Secrets projects OIDC keys. |
| Maintenance | Talos handles OS upgrades. Kured is excluded. Descheduler checks for duplicate stateless replicas in cloudlab-lab. |
| Identity | Kanidm and Dex with a Grafana OIDC client. No global secret bundle. |
| Logs | Single-binary Loki on 10 GiB Longhorn storage with 72-hour retention. Alloy collects local container logs on each node. |
| Tools | Excalidraw, OpenSpeedTest and authenticated ntfy with an Alertmanager webhook. |
| Replacement | Traefik replaces ingress-nginx. Longhorn replaces Rook Ceph. Elastic Stack and ECK are excluded. |

## Outside the deployment

Leave Gitea, Woodpecker, Harbor, Zot, Flask Watchlist, Portfolio and PulseHub
in the [legacy archive](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd).
This does not retire services hosted outside Kubernetes. Other legacy
components require a separate decision before adding manifests.
