# CloudLab operations

Use the kubeconfig and SSH forward from the [Proxmox guide](README.md)
for read-only checks and maintenance. Scheduled backups run inside VM 100.

## Secrets outside Git

Provision these Kubernetes Secrets in `cloudlab-lab` using authorized
credential storage before starting their consumers. Secret references are
declared in [the component manifests](components/).

| Secret | Consumer and keys |
| --- | --- |
| `health-auto-export` | Health Auto Export and MongoDB use `mongo-root-password`, `mongo-app-password`, `read-token`, and `write-token`. |
| `grafana-admin` | Grafana uses `admin-user` and `admin-password`. |
| `cloudlab-alertmanager` | Alertmanager uses the native `alertmanager.yaml` configuration. |
| `cloudflared` | The connector uses the existing CloudLab Tunnel `token`. |

## Private n8n setup

With the Proxmox kubeconfig selected, run
`kubectl -n cloudlab-lab port-forward service/n8n 5678:5678`
and open http://localhost:5678 to register the owner. No ingress is
published. Workflows can initiate outbound connections.

The new database and generated encryption key live together on
`n8n-fresh`. The COS job excludes this volume. Back up the entire
directory consistently before reinstalling if new workflows must survive.

## Application backups

The [backup job](backup/backup.sh) exports Uptime Kuma and the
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

The job requires `kubectl`, `restic`, `python3`, `flock`, and `gzip` on
VM 100. It uses the root k3s kubeconfig at `/etc/rancher/k3s/k3s.yaml`.
The [timer](backup/cloudlab-backup.timer) runs daily at 03:20 UTC.

To install the job on a replacement VM 100, provision the credential file
first. Then run from the copied `proxmox/backup` directory:

```sh
sudo install -d -m 0755 /opt/cloudlab-backup
sudo install -m 0755 backup.sh /opt/cloudlab-backup/backup.sh
sudo install -m 0644 export-kuma.py /opt/cloudlab-backup/export-kuma.py
sudo install -m 0644 cloudlab-backup.service cloudlab-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cloudlab-backup.timer
```

Check the timer and the most recent run:

```sh
systemctl list-timers cloudlab-backup.timer
sudo journalctl -u cloudlab-backup.service --since yesterday
```

Use the [migration record](cloudlab-migration.md) and its linked CloudLab
restore guide when selecting a COS snapshot and checking restored data.
Take and retain k3s etcd snapshots and the server token separately,
following the [three-node guide](three-node.md).
