# Prepare the workstation

Use a trusted workstation with encrypted storage. Install 1Password CLI v2,
enable the SSH agent and confirm access to the operator vault. Keep the agent
available for SSH. Use the repository Nix shell or equivalent tools.

## Select the deployment revision

Use a dedicated checkout. Until the replacement is merged, select the
published review branch explicitly. After merge, check out master and set
BRANCH to master. Never reuse the live k3s checkout.

```sh
export BRANCH=redesign/proxmox-mainline
git clone --branch "$BRANCH" https://github.com/fullstackjam/k8s-gitops.git cloudlab-talos
cd cloudlab-talos
nix develop
```

In the development shell, record the commit and check the working tree.

```sh
git rev-parse HEAD
git status --short
export CLOUDLAB_HOME="$HOME/.config/cloudlab"
export PVE_HOST=192.168.2.10
mkdir -p -m 700 "$CLOUDLAB_HOME"
make preview
make router
make validate
make handbook
```

Save `site/cloudlab.html` and the printed router settings on the workstation before disconnecting the old network.

The preview should list IDs 100–102. Validation uses mocked cloud providers
and downloads public artifacts. Neither proves access to a real cluster.
Keep the branch fixed during installation. The preflight compares local HEAD
with the published revision.

## Restore the reference map

Copy the operator reference index from 1Password into
`$CLOUDLAB_HOME/refs.env` with permissions 0600. For a new installation use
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
a temporary state lock. On first adoption expect the existing CloudLab
Tunnel to be imported and two zone-scoped DNS tokens to be created.
Inspect all five proxied CNAME checks. Stop on any unexpected origin,
update, replacement or deletion. On subsequent runs expect no changes
unless the reviewed configuration changed. Do not save plan output in Git.

After the preview, complete the [recovery checklist](recovery.md).
