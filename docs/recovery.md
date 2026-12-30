# Backups and rollback

A same-host reinstall can destroy every VM, every Longhorn replica and the
old control plane in one operation. Three etcd members cannot protect
against that failure. Decide how much downtime and data loss are acceptable
before stopping anything.

## What survives

| Input | What it restores | What it cannot restore |
| --- | --- | --- |
| Git revision | VM inventory, cluster configuration, manifests and dashboards | Application data and live user accounts |
| COS restic snapshot | Sanitized Kuma database and compressed Health MongoDB archive | Kuma users, notifications and other PVCs |
| Encrypted recovery seed | Kuma user rows, selected application Secrets, connector and backup configuration | MongoDB and Kuma data files |
| 1Password | Recovery identity, deployment credentials and references | Changes made after the last export |
| Independent machine backup | A possible return to the source cluster if restored and tested | Writes made after the backup |

Preserve n8n workflows and its encryption key together if they matter.
The replacement intentionally starts n8n empty. Export UI-only Grafana
dashboards, identity data and other required volumes separately. Prometheus
and Loki history, ntfy data, Kanidm users and Talos identities are outside
the application backup. Record which losses are acceptable.

## Rehearse before the outage

With an existing encrypted seed in the operator directory, run
`make check-backup`. This resolves only the age identity, decrypts the
archive locally and reads COS using its embedded backup credentials.
It uses temporary storage and read-only restic commands without a repository
lock. Avoid running concurrently with pruning. Expect a snapshot timestamp,
ID and successful SQLite and gzip checks. No source API is contacted.
A rehearsal does not refresh the seed or establish that the snapshot is
current enough for the outage.

## Final export

1. Record the last good monitoring sample and Health upload time. Pause
   producers before the final backup. Keep the source Kubernetes API reachable.
2. Confirm a successful **source** backup after the last required write.
   The export command consumes an existing COS snapshot. It does not start
   a fresh database dump. Confirm the timestamp and retained snapshot ID.
3. Check the 1Password `SOURCE_CONFIG` reference against the **current Talos
   cluster**. A legacy k3s export or the new cluster's API forward can point
   to a different database. With the same source kubeconfig and tunnel used
   for export, compare the nodes and the Flux revision to the running system.

```sh
kubectl --kubeconfig "${SOURCE_KUBECONFIG:?select the current source}" get nodes -o wide
kubectl --kubeconfig "$SOURCE_KUBECONFIG" -n flux-system get gitrepository proxmox-lab
kubectl --kubeconfig "$SOURCE_KUBECONFIG" -n cloudlab-lab rollout status deploy/uptime-kuma --timeout=60s
```

The commands above only inspect the supplied file. The export itself reads
`SOURCE_CONFIG` from 1Password. If the endpoint uses loopback, keep the
source SSH forward open until the export completes.

Run the following while the source is still working.

```sh
make credentials
make backup
```

This reads selected Secrets and Kuma users, retrieves the two existing COS
exports, checks SQLite integrity and schema compatibility, reads the gzip
stream, and tests an age encryption round trip. A full MongoDB restore
is verified later on the replacement. A failed check leaves the previous
seed in place. Never interpret an old file as evidence of a successful run.

Before reading Secrets, export checks for three Ready Talos control-plane
nodes named talos-100 through talos-102. Verify the source API and CA separately
because rehearsals can reuse these names.

New encrypted seeds include the verified snapshot ID. Both verification and
restore use that ID and reject a conflicting selection. Set `SNAPSHOT` before
`make backup` to choose a specific export. For older archives, set it explicitly
before verification and keep it through activation. Retain the selected
snapshot for the entire outage. The normal retention policy is 30 days.

## Wipe decision

- [ ] The seed at `$K8S_GITOPS_HOME/recovery-seed.age` has a second copy off the PVE host and workstation.
- [ ] The matching age identity can be recovered independently and the COS snapshot is accessible.
- [ ] Source writes are paused and any gap after the snapshot is recorded.
- [ ] Required excluded volumes have separate copies.
- [ ] A tested independent rollback image exists, or the operator accepts recovery from Git and application backups only.
- [ ] The old public connector will stay stopped during the replacement.

**Stop if any required item is unresolved.** Changing the boot disk or
installing ZFS can remove the original pool. Keeping the original disk
disconnected and installing on another disk preserves more recovery options.

## If the replacement fails

Before wiping, resume the original services and producers if abandoning the
attempt. After wiping, use the independent machine backup or repair the new
installation using the pinned inputs. A Git revert cannot restore a disk.
After public activation, freeze writes and preserve new data before considering
a rollback. Stop the new connector and backup timer before restoring the old
one. Never allow two clusters to write the same application or backup stream.
