# Prepare the workstation

Use a trusted workstation with encrypted storage. Install 1Password CLI v2,
enable the SSH agent and confirm access to the operator vault. Keep the agent
available for SSH. The workstation needs Git, Make and Nix with the
`nix-command` and `flakes` features enabled, or equivalent tools already
installed. Only the operator workstation uses Nix. PVE and Talos do not.

## Select the deployment revision

Use a dedicated checkout. Until the replacement is merged, select the
published review branch explicitly. After merge, check out master and set
BRANCH to master. Keep the legacy k3s checkout separate.

```sh
export BRANCH=redesign/proxmox-mainline
git clone --branch "$BRANCH" https://github.com/fullstackjam/k8s-gitops.git k8s-gitops
cd k8s-gitops
make tools
```

`make config-home` prints the active configuration directory. New installations
use `~/.config/k8s-gitops`. Existing installations keep their previous directory
until the new one exists. Set `K8S_GITOPS_HOME` to select a directory explicitly.

In the development shell, record the commit and check the working tree.

```sh
git rev-parse HEAD
git status --short
export K8S_GITOPS_HOME="$(make -s config-home)"
export PVE_HOST=192.168.2.10
mkdir -p -m 700 "$K8S_GITOPS_HOME"
make preview
make router
make check
```

`make tools` opens the locked shell. If you already have equivalent tools,
omit that step. Use `make help` to list safe entry points. Bare `make` starts
live provisioning. Run `make check` before the outage while public downloads
are available. The lock file does not cache Helm charts or OS images.

Save `site/k8s-gitops.html` and the printed router settings on the workstation before disconnecting the old network.

The preview should list IDs 100–102. Validation uses mocked cloud providers
and downloads public artifacts. Neither proves access to a real cluster.
Keep the branch fixed during installation. The preflight compares local HEAD
with the published revision.

## Restore the reference map

Copy the operator reference index from 1Password into
`$K8S_GITOPS_HOME/refs.env` with permissions 0600. For a new installation use
`ansible/refs.env.example` as the field list. Each line maps a variable to
an `op://` reference using IDs. Never paste resolved values into this file.
Run `make credentials`. It lists missing fields without reading the vault.
A configured reference still needs a valid item and access permission.

| Operation | Identity used |
| --- | --- |
| Export | Source kubeconfig, age identity, legacy SSH public key and four restic fields |
| Preflight | Age identity and application settings, plus the SSH agent |
| Cloud plan and apply | Dedicated COS state user, read-only Cloudflare account token, account token provisioner and IDs |
| Rebuild and activate | COS state access and platform inputs. The connector comes from the encrypted seed |
| Verify | PVE SSH agent and a fresh private Kubernetes configuration |

Keep DNS token provisioning separate from the read-only route checks.
The provisioner can create powerful credentials. Restrict vault access.
Application backup keys must never double as Terraform state keys.
The state contains DNS tokens, so protect its historical versions too.

## Preview cloud changes

```sh
make plan
```

This reads live cloud resources and initializes the backend. It may take
a temporary state lock. On first adoption expect the existing
Tunnel to be imported and two zone-scoped DNS tokens to be created.
Inspect all five proxied CNAME checks. Stop on any unexpected origin,
update, replacement or deletion. On subsequent runs expect no changes
unless the reviewed configuration changed. Do not save plan output in Git.

After the preview, complete the [recovery checklist](recovery.md).

## Optional isolated boot rehearsal

From the repository root, run `nix develop .#rehearsal --no-update-lock-file`
to load the optional VM tools. This shell excludes the cloud tooling.
On a workstation with QEMU x86 emulation, talosctl at the pinned version,
xz, jq, shasum and either genisoimage or macOS hdiutil, set TALOS_IMAGE
to the absolute path of the nocloud.raw.xz artifact in
`proxmox/rebuild/artifacts.tsv`. Run `make test-talos-boot`.
Allow 8 GiB guest memory plus overhead. This test requires sparse file
support and free loopback ports 55000–55002.

The script checks the image hash, creates disposable keys and boots each
machine separately with a temporary system disk and a VirtIO Block data
disk. Restricted user networks provide private DHCP and a loopback-only
Talos API forward. The test checks hostnames, IPs, disk serials and XFS
mounts. It does not establish an etcd quorum or install Kubernetes add-ons.
The real PVE environment must still pass network, time and storage checks.

### Rehearsal evidence

Talos v1.14.9 booted in x86_64 QEMU emulation on an ARM workstation.
All three configurations passed independently. Each reported the expected
node name, reserved LAN address, private kubelet IP, LABDATA serial and
XFS mount. The earlier SCSI data drive exposed a by-id link but no
Disk serial, leaving the user volume in a failed state. Keep the system
image on scsi0 and use virtio0 for data.

With external networking disabled the guests waited for clock sync.
The isolated result only covers the local boot path. Run the
[installation checks](install.md) on PVE to verify the real leases,
time service, etcd quorum, Cilium and restored applications.
