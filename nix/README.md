# Workstation tools

Use Git, Make and Nix with flakes enabled on the workstation. No Nix
installation is required on Proxmox or the Kubernetes nodes. The normal
shell does not start provisioning, read 1Password or select a cluster.

| Task | Command |
| --- | --- |
| Enter the operator shell | `make tools` |
| Validate and build the handbook | `nix develop --no-update-lock-file -c make check` |
| Work on docs only | `nix develop .#docs --no-update-lock-file -c make handbook` |
| Rehearse isolated guests | `nix develop .#rehearsal --no-update-lock-file` then follow the [boot guide](../docs/prepare.md#optional-isolated-boot-rehearsal) |

Inside the operator shell, use `make test` for the local Python suite.
To isolate a failure, run `make validate-terraform`, `make validate-shell`,
`make validate-ansible` or `make validate-kubernetes`. The last target renders
Flux and Helm resources. Full validation downloads providers, charts and
schemas. It needs network access even when the shell is cached.

Keep the 1Password CLI and SSH agent on the host. No vault session is
required for CI. Do not put credential files in the checkout or Nix store.
See the [operator runbook](../ansible/README.md) for live commands.

## Maintain the toolchain

- Update the nixpkgs revision in [flake.nix](../flake.nix) and run
  `nix flake lock`. Commit the generated lock with the input change.
- [Talos CLI](talosctl.nix) uses the release URL from the
  [PVE artifact list](../proxmox/rebuild/artifacts.tsv) and the
  [platform checksums](../talos/cli.sha256). Update these with the
  [machine configuration version](../talos/render.py).
- [Terraform](terraform.nix) uses official release binaries. Update all
  four archive hashes with the CLI version. The provider lock in
  `external/` is separate. Validation reads it with the COS backend disabled.
  After an intentional provider change, refresh all platform checksums with
  `terraform -chdir=external providers lock -platform=darwin_arm64 -platform=darwin_amd64 -platform=linux_amd64 -platform=linux_arm64`.
- Run `nix flake check --no-build --all-systems --no-update-lock-file`
  to evaluate all four platforms. CI executes the operator and docs
  shells on Linux and macOS. The QEMU rehearsal is opt-in.
