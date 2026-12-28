terraform {
  required_providers {
    cloudflare = {
      source = "cloudflare/cloudflare"
    }
  }
}
data "cloudflare_api_token_permission_groups_list" "groups" {}
locals {
  zone_permissions = { for p in data.cloudflare_api_token_permission_groups_list.groups.result :
  p.name => p.id if contains(p.scopes, "com.cloudflare.api.account.zone") }
}
output "zone" {
  value = local.zone_permissions
}
