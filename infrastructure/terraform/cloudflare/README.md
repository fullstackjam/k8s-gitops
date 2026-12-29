# Cloudflare ownership and state

This root is independent of the archived Terraform Cloud workspace. Do not
point it at the old state. Use a private, versioned COS bucket with dedicated
credentials. The [1Password wrapper](../../ansible/README.md) renders a temporary backend file from STATE_BUCKET and STATE_REGION with
the actual bucket name including its app ID and matching region.

```hcl
bucket = "your-state-bucket-appid"
region = "na-ashburn"
```

The wrapper sets TF_BACKEND automatically. Provide TENCENTCLOUD_SECRET_ID
and TENCENTCLOUD_SECRET_KEY via the operator credential store. The
[native COS backend](https://developer.hashicorp.com/terraform/language/backend/cos)
uses server-side encryption and locking. Grant bucket listing on the dedicated bucket and GetObject, PutObject and
DeleteObject under `homelab/proxmox/*`. The backend lock also uses DescribeTags,
CreateTag and DeleteTag. These tag permissions extend beyond the COS prefix.
Protect the state identity accordingly.
State contains the issued API tokens. Restrict state access independently
from the application backup account.

Set CLOUDFLARE_API_TOKEN, TF_VAR_account_id and TF_VAR_tunnel_id via the
credential store. The default provider reads the Tunnel and the selected
zone and DNS records. TF_VAR_token_provisioner is a separate sensitive,
ephemeral variable for the aliased account token provider. Only the permissions
module and the two cloudflare_account_token resources use this provider.
Protect the provisioner as a privileged operator credential. Run
`make plan` from the repository root. Check for the import of
`<account_id>/<tunnel_id>`, five read-only DNS checks and two new
zone-limited API tokens. Stop on any unexpected edit. Token values are available at
creation only. Do not import old tokens without their original values.

`make external` requests interactive approval. Terraform preserves the
Tunnel identity and leaves its existing ingress list, DNS records and
connector token intact. [DNSControl](https://github.com/fullstackjam/dns-config) owns all current public records.
External DNS owns only Service records under `apps.fullstackjam.com`
labeled `cloudlab.fullstackjam.com/publish=true` with an explicit hostname
and target. It uses a distinct TXT owner and upsert-only policy. A DNS
record alone does not set up a Tunnel route. No service opts in by default.
Before labeling a Service, reserve its DNS and ownership TXT records in
DNSControl so two controllers cannot reconcile the same names. Avoid
pushing DNSControl changes during temporary DNS-01 challenges.
cert-manager uses separate DNS-01 credentials. Both tokens have DNS Write
and Zone Read within fullstackjam.com. The publication filter is enforced
by the controller, not a Cloudflare subdomain ACL.

`make validate` runs a mocked Terraform plan and tests ownership boundaries
without reading live state. Neither this check nor the Ansible preview
authorizes an apply.
