.DEFAULT_GOAL := up
export BRANCH ?= master
export SNAPSHOT ?= latest
export ACTIVATE ?= 0
export PVE_HOST
export SETTINGS
export SEED
export TF_BACKEND
export AGE_RECIPIENT
export SOPS_AGE_KEY_FILE

.PHONY: up preflight preview init plan external rebuild smoke-test validate
up: preflight
	$(MAKE) external
	$(MAKE) rebuild

preflight:
	@test -n "$$PVE_HOST" && test -f "$$SEED" && test -f "$$SOPS_AGE_KEY_FILE" && test -n "$$SETTINGS" || { echo "See ansible/README.md for required inputs"; exit 1; }
	@test "$$(git rev-parse HEAD)" = "$$(git ls-remote --exit-code https://github.com/fullstackjam/k8s-gitops.git "refs/heads/$$BRANCH" | cut -f1)"
	@test -z "$$(git status --porcelain --untracked-files=no)"
	@python3 scripts/seed.py check
	ansible-playbook -i "$$PVE_HOST," ansible/site.yml --tags guard

preview:
	ansible-playbook -i localhost, ansible/site.yml --check

init:
	@test -f "$$TF_BACKEND" || { echo "Set TF_BACKEND to an absolute COS backend configuration path"; exit 1; }
	terraform -chdir=external init -input=false -backend-config="$$TF_BACKEND"

plan: init
	terraform -chdir=external plan -input=false

external: init
	terraform -chdir=external apply

rebuild: preflight
	ansible-playbook -i "$$PVE_HOST," ansible/site.yml

smoke-test:
	./scripts/smoke.sh

validate:
	terraform -chdir=external fmt -check -recursive
	terraform -chdir=external init -backend=false -input=false
	terraform -chdir=external validate
	terraform -chdir=external test
	shellcheck -x scripts/smoke.sh scripts/validate-proxmox.sh proxmox/rebuild/up.sh proxmox/rebuild/guest.sh
	ansible-playbook -i localhost, ansible/site.yml --syntax-check
	$(MAKE) preview
	python3 -m unittest discover -s test
	./scripts/validate-proxmox.sh
