# AGENTS.md

This repository manages the k8s-gitops deployment on Proxmox. See [README.md](README.md) for
the architecture, service inventory, and operating guides.

## Layout

| Path | Purpose |
| --- | --- |
| `nix/` | Locked operator, documentation and boot rehearsal shells |
| `ansible/` | Workstation orchestration and VM checks |
| `external/` | Terraform Cloudflare resources and COS backend |
| `kubernetes/sync/` | Cluster Flux bootstrap objects |
| `kubernetes/cluster/` | Root Flux Kustomization and the component dependency graph |
| `kubernetes/components/` | Platform and application manifests |
| `proxmox/rebuild/` | Fresh PVE host, guest, and application recovery entry point |
| `proxmox/pve/` | Proxmox host inventory and VM autostart policy |
| `talos/` | NoCloud machine configuration, extensions and Cilium |
| `proxmox/backup/` | COS backup program and systemd units |
| `kubernetes/migrations/` | One-time volume migration manifests |
| `docs/` | GitHub Pages source |

## Verify changes

- Use `make tools` for the locked shell and `make check` for validation plus the handbook.
- Use `make validate` for local tests and `make preview` for a host-free Ansible preview.
- Run `./scripts/validate-proxmox.sh` from the repository root. It requires Flux,
  kubectl, Helm, Mike Farah's yq, kubeconform, PyYAML and jsonschema.
- Run `make handbook` for GitHub Pages changes. It runs strict MkDocs and verifies offline links.
- For rebuild changes, run `bash proxmox/rebuild/up.sh --plan` and validate shell syntax.
- For live verification, follow the checks in
  [proxmox/README.md](proxmox/README.md) with an explicit Proxmox kubeconfig.

## Operating boundaries

- Keep the legacy k3s branch separate. Existing Talos installations may still use
  the `proxmox/cluster` compatibility entry point. Preserve resource names, namespaces, sync paths,
  and PVC identities stable unless the task includes a migration.
- `make`, `make up`, `make external` and `make rebuild` change remote resources.
- Ask before running mutating live commands, changing Flux's deployed source,
  or pushing directly to `master`.
- `make check-backup` reads COS with the archived credentials. `make backup` also reads the source cluster.
- Keep kubeconfigs, tokens, plaintext Secrets, backups, and backup credentials
  outside Git.
- Write docs, comments, and commits in English. Use Conventional Commits.
