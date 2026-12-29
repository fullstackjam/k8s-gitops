# Services and owners

## LAN acceptance

| Browser address | Expected behavior |
| --- | --- |
| https://draw.lab.fullstackjam.com | Excalidraw opens. Preserve browser-local work separately |
| https://speedtest.lab.fullstackjam.com | OpenSpeedTest loads |
| https://ntfy.lab.fullstackjam.com | Subscribe to the alerts topic as subscriber. Test warning delivery |
| https://dex.lab.fullstackjam.com/.well-known/openid-configuration | Issuer matches the Dex hostname |
| https://auth.lab.fullstackjam.com:30444/status | Kanidm responds over its own TLS endpoint |

A reachable issuer does not imply working SSO. Initialize Kanidm privately
and enroll a confidential client named `dex` with PKCE and the exact redirect
URI `https://dex.lab.fullstackjam.com/callback`. Require S256 PKCE and map openid, profile, email
and groups to the empty group `cloudlab_dex_users`. Keep membership empty
until a specific user is approved. Store the client secret in 1Password
and add the KANIDM_CLIENT reference only after registering the client on
this instance. A fresh Kanidm database needs a new registration even if
the old secret is still in the vault. Both the browser and the pods must
resolve the issuer names. Verify the Grafana login redirects through Dex
to Kanidm with S256 on both requests. Keep Grafana sign-up disabled.
Run `make rebuild` on the same managed host. Confirm an existing Grafana user
can sign in before relying on SSO. Preserve administrator access throughout.

## Private n8n

Use the workstation tunnel and register the first owner locally.

```sh
make kubeconfig
export KUBECONFIG="$CLOUDLAB_HOME/talos.yaml"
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
