# Services and owners

## LAN acceptance

Run `make verify` for the [address-pinned HTTPS checks](network.md#verify-private-endpoints-without-local-dns).
The hostnames below identify TLS routes. Opening them in a browser requires
client-side name resolution, including both redirects for interactive SSO.
Keep Grafana local login available.

| HTTPS route | Expected behavior |
| --- | --- |
| https://draw.lab.fullstackjam.com | Excalidraw opens. Preserve browser-local work separately |
| https://speedtest.lab.fullstackjam.com | OpenSpeedTest loads |
| https://ntfy.lab.fullstackjam.com | Subscribe to the alerts topic as subscriber. Test warning delivery |
| https://dex.lab.fullstackjam.com/.well-known/openid-configuration | Issuer matches the Dex hostname |
| https://auth.lab.fullstackjam.com:30444/status | Kanidm responds over its own TLS endpoint |

## Kanidm accounts and Dex

`make up` and `make rebuild` run `make identity-init`'s enrollment routine
after LAN recovery. A new volume starts with an empty access group.
The operator creates two Login items in 1Password Dev, named
`k8s-gitops Kanidm idm_admin <PVC UID>` and `k8s-gitops Kanidm Dex <PVC UID>`.
Allow the operator to read and create these items. Only the Dex client
secret goes to the cluster's identity store. Keep the admin item private.

Run these commands from the operator workstation. The first command can
also finish an interrupted enrollment after checking the vault.

```sh
make identity-init
make list-users
make onboard-user USERNAME=alex FULLNAME='Alex Lee' EMAIL=alex@example.org
make reset-password USERNAME=alex
```

Onboarding creates a person, sets their email, adds them to
`cloudlab_dex_users` and saves a private 15-minute setup link in
`K8S_GITOPS_HOME`. Deliver the link privately and delete the file.
The reset command issues a new link for an existing person. It does not
set a password. Repeating onboarding leaves an existing person unchanged.
If a previous attempt stopped after creating a person, inspect membership
before issuing a new link. Never use this command to grant existing users access.

The confidential client uses S256 PKCE, the exact callback
`https://dex.lab.fullstackjam.com/callback` and openid, profile, email and
groups scopes. Grafana keeps local login and disables auto-registration.
Arrange an existing Grafana account before testing a user's full sign-in.
Verify both redirects and a successful return to Grafana from a LAN browser.
Both browser and pods must resolve the issuer names. A working discovery
endpoint alone does not verify login.

A new database needs its own client and credentials. COS application exports
do not restore Kanidm accounts or their passwords.

## Private n8n

Use the workstation tunnel and register the first owner locally.

```sh
make kubeconfig
export KUBECONFIG="$K8S_GITOPS_HOME/talos.yaml"
kubectl -n cloudlab-lab port-forward service/n8n 5678:5678
```

Open http://localhost:5678 and stop the forward when finished. The fresh
volume includes the database and encryption key. Preserve both together.
There is no public n8n route or scheduled n8n backup.

## Public origins

DNSControl owns the current records under fullstackjam.com. The connector
reuses the existing Tunnel only after activation.

| Host label | Acceptance check |
| --- | --- |
| whoami | Returned hostname matches the new pod |
| home | Homepage shortcuts point to the right services |
| status | Kuma history is present. Review paused checks, private monitor credentials and notifications |
| health-ingest | Authenticated reads work and a fresh client upload appears |
| grafana | Dashboards show both historical and new data |

External DNS publishes only explicitly opted-in Services under
apps.fullstackjam.com. A DNS entry alone creates no Tunnel route.
Coordinate DNSControl changes with certificate challenges.

## Routine operations

On PVE, check the daily 03:20 UTC timer and the last service result.
An active timer alone does not verify a successful backup.

```sh
systemctl list-timers cloudlab-backup.timer
systemctl show cloudlab-backup.service -p Result -p ExecMainStatus
journalctl -u cloudlab-backup.service --since yesterday
```

Monitor storage fullness and memory before adding workloads. Keep encrypted
Talos identity and etcd snapshots off-host. Maintain one control plane at a
time. All replicas share physical power and storage. Check quorum and
Longhorn volume health between reboots. Single-replica workloads may stop
while their guest is offline.

## Capacity before a rebuild

The three guests have 12 virtual CPUs and 24 GiB of RAM in total. The nine
single-replica Deployments and StatefulSets under `kubernetes/apps` request
430m CPU and 1008 MiB of memory for their regular containers.

| Workload | CPU request | Memory request |
| --- | ---: | ---: |
| Health Auto Export and MongoDB | 150m | 512 MiB |
| n8n | 100m | 256 MiB |
| Homepage, Whoami and Uptime Kuma | 150m | 192 MiB |
| Excalidraw, Speedtest and Smoke | 30m | 48 MiB |

These totals exclude Jobs, Talos, control-plane services, monitoring, storage
and other platform components. Prometheus alone requests 512 MiB and has a
2 GiB limit. Review node allocatable memory, peak usage during a backup and
storage recovery before reducing requests. Longhorn defaults to one replica.
A volume can remain unavailable while its only replica is offline. Verify
the actual replica count and an independent backup before stopping a node,
then confirm that the volume reattaches and the smoke marker survives. Check for Pending pods
and OOM kills during a single-node restart. Single replicas can interrupt
service during rescheduling even when spare capacity is available.
