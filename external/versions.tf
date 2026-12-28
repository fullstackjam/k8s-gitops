terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.17.0"
    }
  }
  backend "cos" {
    prefix  = "homelab/proxmox"
    encrypt = true
  }
}
provider "cloudflare" {}
