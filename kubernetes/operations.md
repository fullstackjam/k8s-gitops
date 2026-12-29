# k8s-gitops operations

Use the kubeconfig and SSH forward from the [Proxmox guide](../infrastructure/proxmox/README.md)
for read-only checks and maintenance. Scheduled backups run on the PVE host after activation.

## Secrets outside Git

The rebuild restores the following Secrets in `cloudlab-lab` from the encrypted seed, except the connector which is restored in `infra` during activation. Secret references are
declared in [the service inventory](README.md).

| Secret | Consumer and keys |
| --- | --- |
| `health-auto-export` | Health Auto Export and MongoDB use `mongo-root-password`, `mongo-app-password`, `read-token`, and `write-token`. |
| `grafana-admin` | Grafana uses `admin-user` and `admin-password`. |
| `cloudlab-alertmanager` | Alertmanager uses the native `alertmanager.yaml` configuration. |
| `infra/cloudflared` | The connector uses the existing Cloudflare Tunnel `token`. |

## Private n8n setup

With the Proxmox kubeconfig selected, run
`kubectl -n cloudlab-lab port-forward service/n8n 5678:5678`
and open http://localhost:5678 to register the owner. No ingress is
published. Workflows can initiate outbound connections.

The new database and generated encryption key live together on
`n8n-fresh`. The COS job excludes this volume. Back up the entire
directory consistently before reinstalling if new workflows must survive.

## Application backups

The [backup job](../infrastructure/proxmox/backup/backup.sh) exports Uptime Kuma and the
`health-auto-export` MongoDB database to the existing restic repository
in Tencent COS. The Kuma export includes monitors and heartbeat history.
Kuma login credentials, monitor credentials, and notification settings
require separate recovery. The job keeps snapshots for 30 days and
validates a 5% subset of repository data after each run. n8n, Grafana,
and Prometheus data are outside this job's scope.

The systemd service expects the scripts in `/opt/cloudlab-backup`
and a root-owned, mode-0600 `/etc/cloudlab/backup.env` with these values
from credential storage:

- `RESTIC_REPOSITORY`
- `RESTIC_PASSWORD`
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`

The timer starts daily at 03:20 UTC. It uses the pinned kubectl and private
kubeconfig under `/var/lib/cloudlab-talos`. Check certificate expiration
and renew the kubeconfig before it expires. Monitor the timer and service
on PVE. A failed run retries after 15 minutes.

```sh
systemctl list-timers cloudlab-backup.timer
journalctl -u cloudlab-backup.service --since yesterday
```

Keep [Talos identity and etcd backups](../infrastructure/talos/README.md) separately.
