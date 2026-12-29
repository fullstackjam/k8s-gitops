.DEFAULT_GOAL := up
export BRANCH ?= master
export SNAPSHOT ?= latest
export ACTIVATE ?= 0
export PVE_HOST
export OLD_OFFLINE
export CLOUDLAB_HOME ?= $(HOME)/.config/cloudlab
IDENTITY := identity-init onboard-user reset-password list-users
.PHONY: $(IDENTITY)
$(IDENTITY):
	@python3 scripts/identity.py $@

OPERATOR := credentials up backup check-backup doctor router kubeconfig disconnect verify activate init plan external rebuild preflight
.PHONY: $(OPERATOR) _preflight _init preview smoke-test validate
$(OPERATOR):
	@python3 scripts/cloudlab.py $@

_preflight:
	@test -n "$$PVE_HOST" && test -f "$$SEED" && test -f "$$SOPS_AGE_KEY_FILE" && test -n "$$SETTINGS" || { echo "See ansible/README.md for required inputs"; exit 1; }
	@test "$$(git rev-parse HEAD)" = "$$(git ls-remote --exit-code https://github.com/fullstackjam/k8s-gitops.git "refs/heads/$$BRANCH" | cut -f1)"
	@test -z "$$(git status --porcelain --untracked-files=no)"
	ansible-playbook -i "$$PVE_HOST," ansible/site.yml --tags guard

preview:
	ansible-playbook -i localhost, ansible/site.yml --check

_init:
	@test -f "$$TF_BACKEND" || { echo "Set TF_BACKEND to an absolute COS backend configuration path"; exit 1; }
	terraform -chdir=external init -input=false -backend-config="$$TF_BACKEND"

smoke-test:
	./scripts/smoke.sh

validate: export TF_DATA_DIR := $(CURDIR)/external/.terraform-validation
validate:
	terraform -chdir=external fmt -check -recursive
	terraform -chdir=external init -backend=false -input=false
	terraform -chdir=external validate
	terraform -chdir=external test
	shellcheck -x test/boot-talos.sh scripts/smoke.sh scripts/validate-proxmox.sh proxmox/rebuild/up.sh proxmox/backup/backup.sh
	ansible-playbook -i localhost, ansible/site.yml --syntax-check
	$(MAKE) preview
	python3 -m unittest discover -s test
	./scripts/validate-proxmox.sh

.PHONY: handbook
handbook:
	mkdocs build --strict
	python3 scripts/handbook.py

.PHONY: test-talos-boot
test-talos-boot:
	bash test/boot-talos.sh
