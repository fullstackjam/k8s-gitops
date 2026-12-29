variable "token_provisioner" {
  type      = string
  sensitive = true
  ephemeral = true
}
provider "cloudflare" {
  alias     = "provisioner"
  api_token = var.token_provisioner
}

variable "account_id" {
  type = string
}
variable "tunnel_id" {
  type = string
  validation {
    condition     = can(regex("^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$", var.tunnel_id))
    error_message = "Supply the existing Cloudflare Tunnel UUID."
  }
}

data "cloudflare_zone" "home" {
  filter = { name = "fullstackjam.com" }
}

# Adopt the connector identity only. Cloudflare retains the live ingress list.
import {
  to = cloudflare_zero_trust_tunnel_cloudflared.cloudlab
  id = "${var.account_id}/${var.tunnel_id}"
}
resource "cloudflare_zero_trust_tunnel_cloudflared" "cloudlab" {
  account_id = var.account_id
  name       = "cloudlab"
  config_src = "cloudflare"
  lifecycle {
    prevent_destroy = true
    postcondition {
      condition     = self.id == var.tunnel_id
      error_message = "Unexpected Cloudflare Tunnel identity."
    }
  }
}

# DNSControl owns these records. Fail before accepting a different origin.
data "cloudflare_dns_record" "public" {
  for_each = toset(["home", "status", "grafana", "whoami", "health-ingest"])
  zone_id  = data.cloudflare_zone.home.zone_id
  filter = {
    name = { exact = "${each.key}.fullstackjam.com" }
    type = "CNAME"
  }
  lifecycle {
    postcondition {
      condition     = self.proxied && trimsuffix(self.content, ".") == "${var.tunnel_id}.cfargotunnel.com"
      error_message = "Check the DNSControl record and the selected tunnel before deployment."
    }
  }
}

module "permissions" {
  providers  = { cloudflare = cloudflare.provisioner }
  source     = "./modules/permissions"
  account_id = var.account_id
}

resource "cloudflare_account_token" "dns" {
  provider   = cloudflare.provisioner
  account_id = var.account_id
  for_each   = toset(["external-dns", "cert-manager"])
  name       = "cloudlab-${each.key}"
  policies = [{
    effect            = "allow"
    permission_groups = [for name in ["Zone Read", "DNS Write"] : { id = module.permissions.zone[name] }]
    resources         = jsonencode({ "com.cloudflare.api.account.zone.${data.cloudflare_zone.home.zone_id}" = "*" })
  }]
  lifecycle {
    prevent_destroy = true
  }
}

output "dns_tokens" {
  sensitive = true
  value     = { for name, token in cloudflare_account_token.dns : name => token.value }
}
