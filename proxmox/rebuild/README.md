# Rebuild CloudLab on a fresh PVE installation

Install Proxmox VE on an x86-64 host named `pve`, with an internet-reachable
management LAN on `vmbr0` and ZFS storage registered as `local-zfs`. For the
R28S, use LAN `192.168.2.0/24`, gateway `192.168.2.1`, and DHCP for the guest
management interfaces. The installer-selected management address of PVE stays
in service throughout this process.

## Keep the recovery inputs off the host

Before reinstalling, export an up-to-date recovery seed from the working cluster.
Save it encrypted on a separate device. The existing COS repository supplies
the data snapshots. The seed supplies the SSH public key, COS/restic settings,
Kuma user records, and Kubernetes Secrets for Health Auto Export, Grafana,
Alertmanager, and the existing Cloudflare Tunnel.

From an operator workstation with the working kubeconfig, provide a copy of
VM 100's root-only `/etc/cloudlab/backup.env` through a protected local path:

```sh
umask 077
python3 proxmox/rebuild/recovery.py export \
  --kubeconfig "$LAB_KUBECONFIG" \
  --backup-env /secure/path/backup.env \
  --ssh-pub ~/.ssh/id_ed25519.pub \
  --destination /secure/path/cloudlab-seed
```

Encrypt the directory for offline storage. Treat the seed as confidential.
Return the decrypted directory to `/root/cloudlab-seed` on the new PVE host
with owner `root` and mode 0700 before rebuilding.

For an age-encrypted tar archive, decrypt and extract it from a protected
operator workstation using the matching age identity, then securely copy the
resulting `cloudlab-seed` directory to the new host:

```sh
umask 077
age --decrypt -i /secure/path/age-identity.txt /secure/path/recovery-seed.age | tar -xzf -
```

## One-command rebuild

Use Git to clone the published deployment branch from the PVE console. The
rebuild entry point installs any missing host tools from the PVE installer's
Debian base package sources.

```sh
git clone https://github.com/fullstackjam/k8s-gitops.git
cd k8s-gitops
bash proxmox/rebuild/up.sh --plan
bash proxmox/rebuild/up.sh --seed /root/cloudlab-seed --activate
```

The entry point verifies that the checkout matches the published branch. It
defaults to `master`. To rehearse an approved review branch on a disposable PVE
host, clone that branch and pass `--branch <branch>`. The default recovery point
is the latest CloudLab COS snapshot. Use `--snapshot <id>` for an explicit
snapshot. The job pins the selected snapshot for retries.

Use `--activate` after confirming the old CloudLab Tunnel connector and writers
are stopped. Omitting the flag performs the same cluster and data restore,
ending at LAN acceptance. The command can then be rerun with `--activate`
against the same host and seed. Reserve routes to GitHub and its release assets,
Ubuntu APT, the container registries used by the cluster, chart repositories,
COS, the Health Auto Export build dependencies, and Cloudflare. The fresh
deployment uses the R28S site's own internet access.

The script imports the verified Ubuntu image into VM 100, 101, and 102,
configures fixed VM resources, marks them for autostart, and creates an
isolated host-to-guest bridge on `172.29.233.1/24`. The host uses this bridge
for SSH provisioning. It then builds three embedded-etcd k3s servers, prepares
Longhorn, restores the Kuma and MongoDB exports, and starts Flux. The Tunnel
Secret and the scheduled COS backups are installed after LAN acceptance
when running with `--activate`.

## Resume and verify

The script is intended for a clean PVE host. It refuses existing VM IDs unless
their recorded names, data disk identities, and bootstrap tags belong to this
procedure. It formats only the newly allocated empty guest data disks and
keeps the recovery state and per-host SSH identity in
`/var/lib/k8s-gitops-rebuild`. Keep that directory protected. After correcting
an error, rerun the same command and check the stage reported by the script.

The restored services include Homepage, whoami, Kuma, Health Auto Export
and MongoDB, Grafana, Prometheus, and Alertmanager. Kuma restores the saved
users, monitors, and histories. Review integrations that depend on credentials
and notification settings, which are excluded from the sanitized COS export.
Existing safe HTTP GET monitor state is retained. Grafana dashboards defined in
Git are provisioned, while Prometheus starts a new time series history.
n8n starts empty on a fresh installation. Complete [owner setup](../operations.md#private-n8n-setup) locally. COS does not restore its data or key.

The LAN smoke route checks Traefik and Longhorn. The public activation check
compares the whoami response with the new cluster's pod. After the first
scheduled backup, verify its service result in the
[operations guide](../operations.md#application-backups).
