# Rebuild from the operator workstation

Use a standalone, freshly installed Proxmox host named `pve`, an installer
bridge `vmbr0`, and active ZFS storage `local-zfs`. Reserve the PVE management
address on the router. Check the SSH host key at the console and enable
root SSH access with your operator public key. Keep SSH host verification on.
The private bridge uses 172.29.233.0/24 regardless of the management subnet.
The three guests need direct internet access for packages, charts and images.

## Prepare once

Use `nix develop` or provide GNU Make, Git, Bash, OpenSSH, curl, age, SOPS,
Ansible Core 2.19, Python 3.12 with bcrypt, PyYAML and jsonschema, Terraform
1.14, jq, Mike Farah yq, Helm, kubectl, Flux, kubeconform and ShellCheck.
Run commands from the repository root. `make preview` and `make validate`
do not connect to a cluster. Validation downloads public charts and providers.

1. Save the [recovery archive](../proxmox/rebuild/README.md) off-host. Refresh
   it before reinstalling. This restores Kuma and MongoDB from COS. The
   matching age private key stays on the workstation.
2. Prepare the [COS backend and Cloudflare access](../external/README.md).
   The one-time Terraform import expects the existing CloudLab tunnel.
3. Set the environment below. Example paths are outside the checkout.
   Use the actual PVE address. Select the published branch explicitly when
   rehearsing on a disposable host. The normal branch after merge is master.

```sh
export PVE_HOST=192.168.2.10
export BRANCH=redesign/proxmox-mainline
export SEED=/secure/recovery-seed.age
export SETTINGS=/secure/platform.sops.json
export SOPS_AGE_KEY_FILE=/secure/operator.agekey
export AGE_RECIPIENT="$(age-keygen -y "$SOPS_AGE_KEY_FILE")"
export TF_BACKEND=/secure/cloudlab.tfbackend
make preview
make plan
make up
```

On first run the controller creates encrypted settings for Grafana SSO and
two ntfy users. Preserve this file alongside the archive. Subsequent runs
reuse it. Ansible copies a restricted bundle to `/root/cloudlab-seed`, never
the age key, the Terraform credentials or the Cloudflare management token.
Protect this directory, `/var/lib/k8s-gitops-rebuild` and the COS state.
Terraform shows its proposed changes before applying them. Reject any plan
that changes an existing route or replaces a resource.

`make` is equivalent to `make up`. It verifies the checkout and host, runs
Terraform, then invokes Ansible. `make rebuild` can reuse initialized
Terraform outputs without applying cloud changes. The playbook verifies
the published revision and performs these stages in order.

1. Validate the recovery snapshot and pinned artifacts. Provision vmbr1 and
   VMs 100–102 with private NoCloud media and autostart. Verify CPU, memory, guest NICs,
   boot order, disk serials, disk sizes and private Talos API reachability.
2. Verify the dedicated Talos data volumes, bootstrap etcd once and deploy Cilium through KubePrism. An existing guest must have matching inventory and ownership tags.
3. Apply Flux, seed credentials and Longhorn. Restore Kuma and MongoDB once,
   reconcile applications and verify LAN storage and authenticated Health reads.

Set `SNAPSHOT` to a COS snapshot ID before first use to override latest.
Retries reuse the pinned snapshot. Never run this play against the original
untagged cluster. A second restore requires a new environment.

## LAN and activation

Reserve the [three fixed MACs](../proxmox/pve/README.md) on R28S. Exclude
192.168.2.200 from DHCP. Resolve draw, speedtest, ntfy and dex under
`lab.fullstackjam.com` to 192.168.2.200. Override auth.lab.fullstackjam.com
to 192.168.2.100 for the Kanidm TLS NodePort. The clients and CoreDNS must
resolve these names. DNS-01 uses the public authoritative zone. None of
the services below have public Tunnel routes.

| LAN URL | Service |
| --- | --- |
| https://draw.lab.fullstackjam.com | Excalidraw, browser-local documents |
| https://speedtest.lab.fullstackjam.com | OpenSpeedTest |
| https://ntfy.lab.fullstackjam.com | Subscribe to `alerts` as `subscriber` |
| https://dex.lab.fullstackjam.com | OIDC issuer |
| https://auth.lab.fullstackjam.com:30444 | Kanidm directly over TLS |

For a fresh setup, connect kubectl through the [private API forward](../proxmox/README.md).
Run `make smoke-test` with an explicit Proxmox KUBECONFIG and trusted LAN DNS.
The public connector waits for the Tunnel Secret during LAN acceptance.
The new Alertmanager configuration mirrors warning and critical webhooks to
the local ntfy alerts topic as JSON. The original notification paths remain
active. Use a test notification before relying on delivery. Outbound Internet
access and DNS-01 are required even during LAN-only validation.

Only after the previous connector and writers are offline, run
`make rebuild ACTIVATE=1` and `make smoke-test ACTIVATE=1`. Activation verifies
whoami against the local pod and enables the daily backup timer.

## Identity enrollment

A fresh Kanidm database has no registered Dex client. Dex initially has an
empty local password database and no gRPC management endpoint. Grafana
keeps its administrator login and disables OAuth auto-registration.
After initializing the Kanidm administrator privately, register a confidential
OIDC client named `dex`, with PKCE, the exact redirect URI
`https://dex.lab.fullstackjam.com/callback`, and a group scope map for
openid, profile, email and groups. See the
[Kanidm OAuth guide](https://kanidm.github.io/kanidm/master/integrations/oauth2.html).
Use `sops edit "$SETTINGS"` to add the top-level string `kanidm` containing
the issued client secret. Run `make rebuild` on the same managed installation.
External Secrets projects separate Dex and Grafana credentials. Flux picks
up the Dex enrollment values on refresh. Verify a login with an existing
Grafana account. For a clean database on another host, remove the stale
kanidm field before starting and enroll again.

Only OIDC material belongs in `identity-inputs`. The store can read that
namespace. No DNS, Tunnel or database keys belong there. Do not store
unencrypted settings, subscriber passwords, or a plan in Git.

## Maintenance limits

Schedule Talos maintenance [one server at a time](../proxmox/three-node.md).
The descheduler considers duplicate replicas in the application namespace
and excludes PVC-backed pods. Single-replica storage and node-pinned
MongoDB mean maintenance can cause downtime. All guests share one host.

The COS job excludes new Kanidm, n8n and ntfy volumes, Loki history and
Grafana UI state. Back up important state separately before any reinstall.
Loki retention is 72 hours. Monitor the 10 GiB claim and log volumes.
