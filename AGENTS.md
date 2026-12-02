# AGENTS.md

Canonical, tool-neutral instructions for coding agents working on `k8s-gitops`.
See [README.md](README.md) for full architecture and service inventory.

## Commands

Run inside the Nix devShell (`nix develop` or `make tools`) when local tools are missing.

```bash
# Verification & tests (Go + Terratest + gotestsum)
make smoke-test                         # Run Smoke tests only
make test                               # Run full integration test suite
cd test && make filter=TestSmoke        # Run a single test by regex

# Infrastructure & GitOps operations (live cluster / cloud — confirm before running)
make                                    # bootstrap -> external -> smoke-test -> post-install -> applications
make metal                              # Bare-metal PXE, prerequisites, kubespray, cilium
make bootstrap                          # ansible-playbook kubernetes/bootstrap.yml (ArgoCD)
make external                           # cd external && make apply (Terraform Cloudflare tunnel/DNS)
make applications                       # kubectl apply -f applications/
cd external && make plan                # Preview Cloudflare Terraform changes
cd metal && make boot|prerequisites|k8s|cilium
```

`KUBECONFIG` is exported by `Makefile` as `$(pwd)/metal/kubeconfig.yaml`.

## Repository layout

| Path | Ownership |
| --- | --- |
| `metal/` | Bare-metal Ansible playbooks (`boot`, `prerequisites`, `kubespray`, `cilium`) and local `kubeconfig.yaml` |
| `external/` | Terraform modules for Cloudflare Tunnel, DNS, and external access |
| `kubernetes/system/*` | Core cluster infra (ArgoCD, cert-manager, ingress-nginx, monitoring, rook-ceph, cloudflared) |
| `kubernetes/platform/*` | Platform services (gitea, grafana, harbor, kanidm, woodpecker, external-secrets) |
| `kubernetes/apps/*` | User workloads |
| `applications/` | Standalone ArgoCD `Application` manifests applied separately |
| `test/` | Go Terratest suites (`smoke_test.go`, `integration_test.go`, `external_test.go`) |
| `scripts/` | Operational helpers (`secrets-init`, `hacks`, `*-admin-password`, `kanidm-reset-password`) |

ArgoCD's single `ApplicationSet` in `kubernetes/system/argocd/values.yaml` auto-discovers charts under `kubernetes/{system,platform,apps}/*`.

## Conventions

- **Helm wrappers**: Each service directory wraps an upstream chart via `Chart.yaml` and `values.yaml`; put custom manifests in `templates/`. Default namespace matches the directory basename.
- **Commits**: Conventional Commits enforced by `.commitlintrc.json` — lowercase type (`feat|fix|chore|docs|style|refactor|perf|test|build|ci|revert`), max 100-char header, no trailing period.
- **Language**: Write docs, comments, and commits in English.

## Boundaries

- **Ask first**: Running any live-infra target (`make`, `make metal`, `make bootstrap`, `make external`, `terraform apply`, `kubectl apply`), running password-reset scripts (`scripts/kanidm-reset-password`), or pushing directly to `master`.
- **Never**: Commit `metal/kubeconfig.yaml`, `external/terraform.tfvars`, Terraform state, or plaintext passwords printed by `scripts/*-admin-password`; edit git submodules (`kubespray`) directly without updating the submodule workflow.

## Verification

- For Helm/manifest edits, render with `helm template` or inspect `kustomize`/YAML validity locally before proposing apply.
- For Terraform edits, run `cd external && make plan` (only when authorized and credentials exist).
- For cluster changes, verify with `make smoke-test` or targeted `cd test && make filter=<TestName>`.
