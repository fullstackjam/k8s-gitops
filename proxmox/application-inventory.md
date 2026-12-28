# CloudLab application decisions

This is the workload selection for the three 8 GiB Proxmox guests. It is
based on the deployed branch's manifests, the CloudLab migration record,
and the legacy archive. The decisions below describe what to operate going
forward. This review changes documentation only.

## Keep on Proxmox

| Workload | Decision |
| --- | --- |
| Health Auto Export and MongoDB | Keep together. The existing client uploads to the authenticated public ingest route. Preserve the database, ingest URL and client token, and COS backups. |
| Grafana | Keep the health dashboards and their data source. Export any dashboards created through the UI before replacing its volume. |
| Uptime Kuma | Keep the status page and external HTTP checks. Preserve its database and review authenticated monitors and notifications separately when restoring. |
| Prometheus and Alertmanager | Keep cluster, disk, and storage alerts. Stay with the current seven-day, 8 GB Prometheus retention. Test notification delivery and measure memory use once the cluster is reachable before changing the sizing. |
| Smoke check | Keep the LAN-only route as a lightweight check of Traefik and the persisted Longhorn marker after a move or restart. |

Longhorn, Traefik, Cloudflare Tunnel, and Flux are platform dependencies.

## Simplify access and defer recovery

| Workload | Decision |
| --- | --- |
| Homepage | Keep the dashboard as a LAN shortcut. Retire its separate public route once any external bookmarks are updated. |
| whoami | Keep it while checking the Tunnel and the R28S migration. After another public origin check is verified, retire the public whoami route. The LAN endpoint remains available for temporary request tracing. |
| n8n | Keep at zero replicas pending a named workflow to restore, a consistent data copy, and its original encryption key. Preserve the source cloud disk and the target claim. Test exports and workflows in isolation before enabling executions. |

Treat either route retirement as a separate change. Check the Cloudflare
edge route, Flux HTTPRoute, and any probes or bookmarks together so that
the public hostname has an intentional outcome. Keep the diagnostic
endpoints during the current Tunnel investigation.

## Leave in the legacy archive

| Legacy workload | Decision |
| --- | --- |
| Portfolio | Continue serving the personal site on Cloudflare Workers. Leave the old Kubernetes deployment definition archived. |
| Flask Watchlist, PulseHub | Leave the Argo CD definitions archived. Establish where the source repo and data live, which users or integrations remain, and how to restore before considering either workload again. |
| Excalidraw, Speedtest | Skip permanent deployments. An on-demand LAN deployment is enough if a local use case comes back. |
| Gitea, Woodpecker | Leave archived. GitHub already hosts the GitOps repository. Revisit only for a repository or build workflow with a local requirement. |
| Harbor, Zot | Leave both archived. The current workloads have no dependency on either registry. If local image hosting becomes necessary, select one registry. |
| Dex, Kanidm, External Secrets, global secrets | Leave the old identity and secret-management stack archived. Review a new application's authentication and secret requirements individually before adding a shared stack. |
| Loki, Elasticsearch and ECK | Leave archived. Use existing workload logs and monitoring until a concrete log retention or search requirement justifies an additional service. |

The [legacy snapshot](https://github.com/fullstackjam/k8s-gitops/tree/archive/legacy-argocd)
preserves deployment definitions. For any legacy application with
persistent data, verify an independent backup before any source volume
cleanup. Applications mentioned only in the old architectural examples,
such as Jellyfin, Matrix, and Paperless, had no application directories in
the archived configuration and are outside the initial workload set.
