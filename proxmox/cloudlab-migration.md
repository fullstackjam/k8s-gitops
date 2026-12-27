# CloudLab migration

The source configuration is [CloudLab revision 325004f](https://github.com/fullstackjam/cloudlab/tree/325004f6de001a2ca37d306dd840bf5bbf363c17).
The Proxmox preview uses the existing Traefik Gateway and the separate
`cloudlab-lab` namespace. Gateway routes use `*.proxmox.home.arpa` on port
30080. The existing CloudLab Tunnel serves the public hostnames through the
Proxmox connector after cutover. Preview routes remain available on port 30080.

| Component | Proxmox migration |
| --- | --- |
| Homepage and whoami | Port the stateless manifests, then check the lab-only routes. |
| Uptime Kuma | Restore the SQLite export to a Longhorn volume. Recreate a lab login and assign restored monitors to it. Review monitor egress and notification settings before starting checks. |
| Health Auto Export and MongoDB | Restore the logical MongoDB archive to Longhorn with lab-only credentials. Validate a read path before enabling phone uploads. |
| Grafana and Prometheus | Port provisioned dashboards and scrape configuration. Check separately for Grafana content created in the UI and metrics history that need their own export. Leave notification delivery disabled during parallel operation. |
| n8n | Obtain a consistent copy of its data and the matching encryption key through a protected channel. Restore with workflow executions and outgoing integrations disabled during verification. The current restic backup procedure omits n8n. |
| Cloudflare Tunnel | Reuse the existing remotely managed tunnel with the Proxmox connector and preserve the public hostnames. |

Set `LAB_IP` to a Proxmox guest's current DHCP address and test the preview:

```sh
curl -fsS --resolve "whoami.proxmox.home.arpa:30080:$LAB_IP" \
  http://whoami.proxmox.home.arpa:30080/
curl -fsS --resolve "home.proxmox.home.arpa:30080:$LAB_IP" \
  http://home.proxmox.home.arpa:30080/
```

Choose `storageClassName: longhorn` explicitly on migrated claims. The
existing k3s local-path provisioner is still needed for the retained smoke
claim, and k3s can reapply its default-class annotation when a server boots.

MongoDB 8 requires AVX. VM 101 uses the Proxmox `x86-64-v3` CPU
model and supplies the `lab.k8s-gitops/avx=true` node label. Verify AVX
inside a guest before adding that label to another node.

For stateful service checks, follow the source
[backup contents and recovery guide](https://github.com/fullstackjam/cloudlab/blob/325004f6de001a2ca37d306dd840bf5bbf363c17/docs/backups.md)
and adapt volume access to the existing Longhorn cluster. Record the selected
snapshot, application-level read checks, and any data that needs a separate
export. The source recovery automation targets a new single-node host and
uses local-path volumes.

## COS restore

The isolated lab recovery uses snapshot `19ad582a`, taken on 2026-12-27 at
11:20 UTC+08:00. The two files listed in the snapshot were verified against
their recorded sizes. Kuma's SQLite integrity check passed and the lab copy
contains five paused monitors and 4,556 heartbeat records. MongoDB restored
43 collections, 124,130 documents, and 85 indexes into its Longhorn volume.

Kuma and Health Auto Export are reachable through authenticated local
port-forwards. The restored Kuma account is lab-specific. n8n remains at
zero replicas because this COS snapshot has no n8n export. Prometheus
starts a new time series history, and Grafana uses the dashboards
provisioned from configuration.

## Public cutover

The source writers were stopped before snapshot `9f6e0ca6` was made. The
Proxmox restore contains 124,716 MongoDB documents and 7,148 Kuma heartbeat
records. The Health Auto Export read API matched the restored count of
8,511 step-count records. The existing Cloudflare Tunnel now reaches the
Proxmox-only origin listener. An authenticated empty health upload and the
public whoami pod identity verified the handover.

n8n is intentionally offline. Its data remains on the original cloud server.
After the source guest shut down and SSH stopped responding, the public
checks passed again. The target backup timer uses the existing COS
repository and retention schedule. The first successful Proxmox backup was
`6cc0053b`, and its repository check passed.
