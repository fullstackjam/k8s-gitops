mock_provider "cloudflare" { alias = "provisioner" }
mock_provider "cloudflare" {
  mock_data "cloudflare_dns_record" {
    defaults = {
      proxied = true
      content = "01234567-89ab-cdef-0123-456789abcdef.cfargotunnel.com."
    }
  }
  mock_data "cloudflare_zone" {
    defaults = { zone_id = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }
  }
}
override_resource {
  target = cloudflare_zero_trust_tunnel_cloudflared.cloudlab
  values = { id = "01234567-89ab-cdef-0123-456789abcdef" }
}
override_module {
  target = module.permissions
  outputs = {
    zone = {
      "Zone Read" = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
      "DNS Write" = "cccccccccccccccccccccccccccccccc"
    }
  }
}
variables {
  token_provisioner = "fixture"
  account_id        = "dddddddddddddddddddddddddddddddd"
  tunnel_id         = "01234567-89ab-cdef-0123-456789abcdef"
}

run "cloudlab" {
  command = plan
  assert {
    condition = length(cloudflare_account_token.dns) == 2 && alltrue([
      for token in cloudflare_account_token.dns :
      token.account_id == var.account_id && one(token.policies).resources == jsonencode({ "com.cloudflare.api.account.zone.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" = "*" })
    ])
    error_message = "Tokens must be restricted to the selected zone."
  }
  assert {
    condition     = length(data.cloudflare_dns_record.public) == 5
    error_message = "Verify every active public origin."
  }
}
run "reject_wrong_origin" {
  command = plan
  override_data {
    target = data.cloudflare_dns_record.public["home"]
    values = {
      content = "wrong.example.org"
      proxied = true
    }
  }
  expect_failures = [data.cloudflare_dns_record.public["home"]]
}
