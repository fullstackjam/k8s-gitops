# CloudLab application decisions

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

## Platform work planned separately

- Keep Traefik and single-replica Longhorn. Omit ingress-nginx and Rook Ceph.
- Keep Terraform for Cloudflare infrastructure. Add cert-manager, external-dns
  and ntfy. Assign each DNS record to exactly one controller.
- Bring back Dex. Redesign shared secrets around explicit per-consumer
  access instead of distributing a global bundle.
- Use Loki for logs. Exclude Elastic Stack and ECK.

## Outside the deployment

Leave Gitea, Woodpecker, Harbor, Zot, Flask Watchlist, Portfolio and PulseHub
in the [legacy archive](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd).
This does not retire services hosted outside Kubernetes. Other legacy
components require a separate decision before adding manifests.
