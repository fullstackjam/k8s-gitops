.DEFAULT_GOAL := up
export BRANCH ?= master
export SNAPSHOT ?= latest
export ACTIVATE ?= 0
export PVE_HOST
export OLD_OFFLINE
export K8S_GITOPS_HOME
IDENTITY := identity-init onboard-user reset-password list-users
.PHONY: $(IDENTITY)
$(IDENTITY):
	@python3 scripts/identity.py $@

OPERATOR := setup-ssh config-home credentials up backup check-backup doctor router kubeconfig disconnect verify activate init plan external rebuild preflight
.PHONY: $(OPERATOR) _preflight _init preview smoke-test validate
$(OPERATOR):
	@python3 scripts/gitops.py $@

_preflight:
	@test -n "$$PVE_HOST" && test -f "$$SEED" && test -f "$$SOPS_AGE_KEY_FILE" && test -n "$$SETTINGS" || { echo "See infrastructure/ansible/README.md for required inputs"; exit 1; }
	@test "$$(git rev-parse HEAD)" = "$$(git ls-remote --exit-code https://github.com/fullstackjam/k8s-gitops.git "refs/heads/$$BRANCH" | cut -f1)"
	@test -z "$$(git status --porcelain --untracked-files=no)"
	ansible-playbook -i "$$PVE_HOST," infrastructure/ansible/site.yml --tags guard

preview:
	ansible-playbook -i localhost, infrastructure/ansible/site.yml --check

_init:
	@test -f "$$TF_BACKEND" || { echo "Set TF_BACKEND to an absolute COS backend configuration path"; exit 1; }
	terraform -chdir=infrastructure/terraform/cloudflare init -input=false -backend-config="$$TF_BACKEND"

smoke-test:
	./scripts/smoke.sh

.PHONY: help tools check test validate-terraform validate-shell validate-ansible validate-kubernetes
help:
	@printf '%s\n' \
	  'make tools      Enter the locked Nix operator shell' \
	  'make test       Run the isolated operator tests' \
	  'make check      Run validation and build the offline handbook' \
	  'make preview    Print the Ansible plan without contacting PVE' \
	  'make setup-ssh  Authorize the operator key on a fresh PVE host' \
	  'make up         Provision live resources (also the default target)'

tools:
	nix develop --no-update-lock-file

check: validate handbook
validate: validate-terraform validate-shell validate-ansible test validate-kubernetes

validate-terraform: export TF_DATA_DIR := $(CURDIR)/infrastructure/terraform/cloudflare/.terraform-validation
validate-terraform:
	terraform -chdir=infrastructure/terraform/cloudflare fmt -check -recursive
	terraform -chdir=infrastructure/terraform/cloudflare init -backend=false -input=false -lockfile=readonly
	terraform -chdir=infrastructure/terraform/cloudflare validate
	terraform -chdir=infrastructure/terraform/cloudflare test

validate-shell:
	shellcheck -x tests/boot-talos.sh scripts/smoke.sh scripts/validate-proxmox.sh infrastructure/proxmox/rebuild/up.sh infrastructure/proxmox/backup/backup.sh

validate-ansible:
	ansible-playbook -i localhost, infrastructure/ansible/site.yml --syntax-check
	$(MAKE) preview

test:
	python3 -m unittest discover -s tests

validate-kubernetes:
	./scripts/validate-proxmox.sh

.PHONY: handbook
handbook:
	mkdocs build --strict
	python3 scripts/handbook.py

.PHONY: test-talos-boot
test-talos-boot:
	bash tests/boot-talos.sh
