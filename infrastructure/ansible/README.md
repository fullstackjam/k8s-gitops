# Rebuild from the operator workstation

Use a standalone, freshly installed Proxmox VE 9 host named `pve`, an installer
bridge `vmbr0`, and active ZFS storage `local-zfs`. Reserve the PVE management
address on the router. Check the SSH host key at the console and enable
root SSH access with your operator public key. Keep SSH host verification on.
The private bridge uses 172.29.233.0/24 regardless of the management subnet.
The three guests need direct internet access for packages, charts and images.

## Host initialization

Leave the Trixie installer repositories in place. The `guard` tag performs
read-only checks before Terraform, including the [source plan](files/pve_sources.py).
The [initialization tasks](initialize.yml) run on `make up` and `make rebuild`
before the remote Git checkout. `make activate` skips initialization.
See [PVE installation and recovery](../../docs/network.md#automatic-host-preparation).

Keep `local` for ISO media and `local-zfs` for VM images. The old LVM
consolidation procedure does not apply to this installation. Talos NoCloud
media replaces the Ubuntu template. Avoid granting setuid to turbostat or
patching the PVE UI with remote scripts.

The host receives CPU, temperature and disk diagnostics, persistent MSR
loading and the [SSH jail](files/sshd.local). The play checks that SSH
listens on port 22, validates Fail2ban before starting or reloading it,
and waits for the jail. See [host checks](../../docs/network.md#host-diagnostics-and-ssh-protection).
No monitoring exporter or dashboard is installed by these tasks.

## Prepare once on the workstation

Install the 1Password CLI v2 separately and use the existing 1Password SSH
agent for the PVE operator key. Follow the [first login guide](../../docs/network.md#authorize-the-workstation)
and run `make setup-ssh` after installing PVE. The command uses the
SSH agent selected by OpenSSH for `PVE_HOST`. It does not use the archive
field `SSH_PUBLIC` or require a recovery seed. The wrapper uses batch mode and strict
host verification. Run from the repository root with `make tools` or the
[equivalent operator tools](../../nix/README.md). Run `make preview` and `make validate`
without any credentials. Validation downloads public artifacts.

```sh
export K8S_GITOPS_HOME="$(make -s config-home)"
mkdir -p -m 700 "$K8S_GITOPS_HOME"
cp -n infrastructure/ansible/refs.env.example "$K8S_GITOPS_HOME/refs.env"
export BRANCH=redesign/proxmox-mainline
export PVE_HOST=192.168.2.10
```

Use the matching clean published branch. After merge BRANCH defaults to master.
Edit the private copy of [refs.env.example](refs.env.example). Use only
`op://vault-id/item-id/field-id` references without spaces or quotes.
Use trusted IDs from your own account. The Make targets never write to the vault. Keep a private copy of the
reference map in 1Password for workstation recovery. When restoring this map,
replace the example file instead of appending duplicate lines. Run
`make credentials` to list missing keys by command. This local inventory
does not resolve secrets, verify authorization or contact a cluster. The
wrapper resolves only the selected references through `op run`. Keep this
directory outside Git on encrypted storage. Do not pass secrets to Make.

| References | Contents |
| --- | --- |
| AGE_IDENTITY | Multiline age private identity matching the archive. Keep independent recovery access. |
| SOURCE_CONFIG | Self-contained kubeconfig text for the explicit export source, with embedded credentials. Verify its endpoint before backup. |
| RESTIC_REPOSITORY, RESTIC_PASSWORD | Existing k8s-gitops repository URL and its original encryption password. |
| AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY | COS object credentials restricted to the backup prefix. |
| SSH_PUBLIC | One SSH public key line for recovery format compatibility. No guest SSH. |
| STATE_BUCKET, STATE_REGION | Dedicated private Terraform COS backend, including bucket app ID. |
| TENCENTCLOUD_SECRET_ID, TENCENTCLOUD_SECRET_KEY | Credentials for that backend. |
| CLOUDFLARE_API_TOKEN, TF_VAR_account_id, TF_VAR_tunnel_id | Read-only Tunnel, zone and DNS token and existing IDs per [external access](../terraform/cloudflare/README.md). |
| TF_VAR_token_provisioner | Existing account token provisioner for the aliased provider. Keep separate from read-only access. |
| GRAFANA_CLIENT, NTFY_PUBLISHER, NTFY_SUBSCRIBER | Three independent random passwords in 1Password. Use 32 URL-safe characters each. |
| KANIDM_CLIENT | Legacy seed input. Leave unset for automatic enrollment. |

The age key and source files live in a private temporary directory during use.
Clean up any remnants after an abrupt interruption. A SOPS-encrypted settings
cache retains bcrypt hashes. The next preflight refreshes it from 1Password.
Ansible copies only the restricted bundle to /root/cloudlab-seed. Protect it,
/var/lib/cloudlab-talos, NoCloud media and Terraform state.

## Consolidate archived deployment inputs

Use one reference map for the previous deployment and this repository.
Keep the original age identity, restic password, repository and Tunnel ID.
Replace any old BACKUP_ENV reference with the four individual restic fields.
The export builds the systemd environment file in private temporary storage.
A verified seed includes a frozen copy for offline recovery. Refresh it after
rotating backup access. An existing seed remains readable.

- Only `make backup` resolves the source administrator kubeconfig. If its
  endpoint is loopback, establish the original source API forward separately.
  The Talos tunnel targets a different cluster. Retire the source credential
  after migration according to the source owner's policy.
- Preflight uses the encrypted seed and platform references. Existing Health,
  Grafana admin, alerting and Tunnel connector Secrets come from that seed.
  The new Grafana client secret is independent of the admin login.
- Terraform plan and apply require the dedicated state credentials and
  Cloudflare read and account provisioning tokens. Do not reuse the retired global API key,
  connector token or CVM keys. The wrapper rejects identical references for
  corresponding COS backup and state keys. Confirm actual IAM scopes separately.
- Rebuild and activation read Terraform outputs using state credentials.
  Neither requires a Cloudflare management token or the source kubeconfig.
  Legacy InfluxDB, archived n8n keys and bare-metal kubeconfigs are excluded.

## Before erasing the source

Run `make check-backup` with an existing seed to rehearse COS reads without a source connection. See the [wipe checklist](../../docs/recovery.md).

Run `make backup` while the source is available. This reads selected Kubernetes
Secrets and Kuma accounts from SOURCE_CONFIG. It downloads an **existing** COS
snapshot into temporary storage, checks Kuma SQLite integrity, user schema
compatibility and the MongoDB gzip stream, then encrypts and verifies the seed
before replacing recovery-seed.age. Allow space for both exports. This does
not create a COS snapshot or test a full MongoDB import. Record the printed
snapshot ID and use `export SNAPSHOT=<id>` for the matching rebuild. Confirm
freshness, copy the encrypted seed off-host, preserve the COS snapshot and
back up excluded volumes separately before wiping anything.

## Router and fresh installation

1. Set the LAN gateway to 192.168.2.1/24. Run `make router` to print a
   dnsmasq fragment. Review it against the firmware and existing DHCP pool.
   Replace overlapping ranges and map records into the firmware UI if needed.
   No router connection is made. Keep .10 and .200 reserved.
2. Install standalone PVE with the host, bridge and ZFS settings above.
   Confirm outbound access, SSH trust and Debian sources. Use one private
   K8S_GITOPS_HOME per host. Run `make doctor` only on the fresh host. It checks
   tools, references, archive readability, DNS, SSH, VM conflicts, AVX, storage
   and Git revision. It probes GitHub and Talos Factory from PVE. Inspect ZFS
   free space and headroom. It cannot prove cloud permissions or image pulls.
3. Run `make plan`. Review the import and scoped tokens. Reject any route
   change or resource replacement. Run `make up` and review Terraform's
   interactive confirmation. This performs real writes and ends at LAN
   acceptance. Use `make rebuild` to reuse existing Terraform outputs.
4. Run `make verify`. It obtains an isolated kubeconfig, opens or reuses the
   private SSH forward and runs smoke tests. For interactive access use
   `make kubeconfig` and `export KUBECONFIG="$K8S_GITOPS_HOME/talos.yaml"`.
   Close the dedicated tunnel with `make disconnect` before switching hosts.
5. After checking restored data and stopping the previous connector and
   writers, run `make activate OLD_OFFLINE=1`. This rechecks LAN readiness,
   runs recovery with activation enabled, checks the public origin, then
   verifies Flux and the backup timer. Check the first scheduled backup.
   Ordinary up and rebuild commands cannot activate the connector.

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
`make activate OLD_OFFLINE=1`. Activation verifies
whoami against the local pod and enables the daily backup timer.

## Identity enrollment

The final workstation task in `make up` and `make rebuild` runs the
[identity workflow](../../docs/services.md#kanidm-accounts-and-dex).
It needs read and create access to 1Password Dev. Run `make identity-init`
to reconcile it separately. The installer marks a newly created empty claim
with its UID in a single-use ConfigMap. Before first administrator recovery
the operator checks that UID and consumes the marker. If recovery or vault
creation fails, inspect Dev first. Never recreate the marker on a populated
database. Missing credentials for an existing database require explicit
administrator recovery. A rerun preserves the registered client, and a
conflicting callback, group scope map or client secret stops enrollment.

By default the commands use the dedicated Talos kubeconfig over the PVE
SSH tunnel and verify the Kanidm TLS hostname on 192.168.2.100 port 30444.
For a pre-existing installation, set `IDENTITY_KUBECONFIG` to a trusted
dedicated kubeconfig and `KANIDM_IP` to its LAN node. Set `KANIDM_EXISTING_UID`
only to the verified original claim UID to select the two legacy unsuffixed
Dev items. Never carry this override to another installation.

Only OIDC material belongs in `identity-inputs`. The store can read that
namespace. No DNS, Tunnel or database keys belong there. Do not store
unencrypted settings, subscriber passwords, or a plan in Git.

## Maintenance limits

Schedule Talos maintenance [one server at a time](../talos/README.md).
The descheduler considers duplicate replicas in the application namespace
and excludes PVC-backed pods. Single-replica storage and node-pinned
MongoDB mean maintenance can cause downtime. All guests share one host.

The COS job excludes new Kanidm, n8n and ntfy volumes, Loki history and
Grafana UI state. Back up important state separately before any reinstall.
Loki retention is 72 hours. Monitor the 10 GiB claim and log volumes.
