# Rebuild k8s-gitops on Proxmox

Use this checklist from the operator workstation. Open the matching documentation
from the checkout you will deploy. The published site follows master.

!!! warning "Protect the running cluster"
    The existing k3s installation follows `redesign/proxmox`. Leave its Flux
    source alone. Use the Talos workflow only on a fresh standalone host.
    Bare `make` runs a live rebuild. Start with `make preview`.

## Before the router arrives

| Check | Evidence to keep outside the repository |
| --- | --- |
| [Workstation](prepare.md) | Clean published branch and commit, passing validation and an accessible 1Password reference map |
| [Infrastructure](prepare.md#preview-cloud-changes) | Terraform plan with the intended import and two scoped tokens, no changes to existing services |
| [Recovery](recovery.md) | Verified seed on another device, usable age key, selected COS snapshot ID and separate copies of excluded data |
| [Network](network.md) | Reviewed DHCP and DNS entries, WAN settings and a fallback management connection |

## During the outage

1. Pause writes and finish the [final export](recovery.md#final-export) while the source API and original network still work.
2. Decide whether to erase the original installation. A rebuild on the same disk removes the quick rollback path.
3. [Configure R28S and install PVE](network.md). Confirm SSH identity, DNS and storage before provisioning.
4. [Install Talos and verify the LAN](install.md). Keep the public connector disabled until restored data passes inspection.
5. [Activate](install.md#activate-once) after the previous connector and writers stop. Confirm the public origin and the first backup.

## After the outage

Finish [application enrollment](services.md), move the deployment record off-host
and test the alert path. A green deployment does not establish that user data
is complete. Check recent timestamps and counts against the pre-wipe record.
If a step fails, use the [failure guide](troubleshoot.md) before retrying.
