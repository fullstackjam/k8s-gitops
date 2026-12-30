# R28S and Proxmox

## Configure the router before installing guests

Save the old router configuration and ISP settings. Keep a wired management
client available. Set WAN authentication and any provider VLAN on the R28S.
Use one DHCP server on the LAN. If the old router remains as an AP, disable
its DHCP server and give it a different management address.

Set the R28S LAN to 192.168.2.1/24 and advertise it as gateway and DNS.
Check the existing reservations below before creating the VMs. Keep the
host, node and Traefik addresses outside the dynamic pool. Rebuilding PVE
does not require changing R28S when these mappings already match.

| Device | MAC on vmbr0 | LAN address | Private address |
| --- | --- | --- | --- |
| PVE | Physical uplink | 192.168.2.10 static | 172.29.233.1 |
| talos-100 | 02:29:23:30:00:00 | 192.168.2.100 | 172.29.233.11 |
| talos-101 | 02:29:23:30:00:01 | 192.168.2.101 | 172.29.233.12 |
| talos-102 | 02:29:23:30:00:02 | 192.168.2.102 | 172.29.233.13 |
| Traefik | Cilium L2 announcement | 192.168.2.200 | — |
| Kubernetes API | Private control-plane VIP | — | 172.29.233.10 |

Use .120 through .199 for dynamic leases. Reserve the three node MACs even
before they appear online. Leave .200 free of static hosts and DHCP leases.
Check that the firmware permits reservations outside its dynamic pool.
If it does not, configure explicit exclusions and reservations in its supported UI.

## Verify private endpoints without local DNS

Keep the three reservations above. Reusing the same MACs after reinstalling
PVE preserves the leases even when the VM IDs change. Never start both
sets of VMs on the same LAN with identical MACs.

The workstation needs a route to the LAN through a local link or WireGuard.
The smoke tests use curl with per-request address overrides. They preserve
the HTTP host, TLS server name and certificate verification. After provisioning,
test the two destinations directly from the workstation.

```sh
curl --noproxy '*' --resolve draw.lab.fullstackjam.com:443:192.168.2.200 -fsS https://draw.lab.fullstackjam.com/ -o /dev/null
curl --noproxy '*' --resolve auth.lab.fullstackjam.com:30444:192.168.2.100 -fsS https://auth.lab.fullstackjam.com:30444/status
```

These overrides apply only to the command. Browser links and interactive
SSO still require reachable issuer hostnames. Preserve public DNS-01
validation and ordinary upstream DNS for downloads.

## Install PVE

- Enable CPU virtualization and power restoration after AC loss in firmware.
  Check AVX support for MongoDB. Confirm the disk serial and the
  [recovery decision](recovery.md) before selecting any install disk.
- Use a standalone x86-64 host with short name `pve`, for example
  `pve.lab.fullstackjam.com`. Set vmbr0 to 192.168.2.10/24 and use
  192.168.2.1 for DNS and gateway. Check local hostname resolution.
- Install PVE 9 on Debian 13 (Trixie). Select ZFS and verify active `local-zfs` VM storage plus `local` ISO
  storage. Allow 696 GiB available for requested virtual disks and additional
  ZFS, OS, temporary image and recovery workspace headroom.
- Leave VM and container IDs 100–102 free. Leave vmbr1 to Ansible.
  Leave the installer APT sources unchanged and finish pending network changes.
  No manual repository edits, disk merging or Ubuntu template are required.

## Authorize the workstation

On the fresh PVE console, display the server's ED25519 host fingerprint.

```sh
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

On the workstation, unlock the 1Password SSH agent. Verify that SSH uses
that agent for the new address. Run the following in an interactive terminal.

```sh
export PVE_HOST=192.168.2.10
make setup-ssh
```

Confirm the displayed **operator key** matches your 1Password key. If
multiple keys are offered, select the exact fingerprint from the list with
`make setup-ssh PVE_KEY_FINGERPRINT='SHA256:...'`. Compare the separate
**host fingerprint** in the SSH prompt with the console before accepting.
If the host key changed, stop and verify the reinstallation at the console.
Only then remove the obsolete entry with `ssh-keygen -R "$PVE_HOST"` and
repeat the command. Never accept an unexpected host key.

Enter the PVE root password at the OpenSSH prompt if requested. Do not put
it in Make variables or files. The command preserves existing authorized
keys and verifies fresh public-key logins without SSH connection sharing.
It does not change password authentication or the Talos guests.
If the normal login fails with many identities, restrict the keys offered
to this host in the SSH agent configuration and retry.

```sh
make doctor
```

## Automatic host preparation

`make up` checks the PVE release, subscription status, bridges, VM ownership,
ISO support and ZFS capacity before Terraform. It expects a standalone host
without a subscription or Ceph. It refuses unfamiliar APT sources.

After Terraform approval, Ansible stages the USTC mirrors for Debian,
security updates and PVE no-subscription. It disables both enterprise feeds.
All four indexes must pass APT signature checks before Ansible replaces
source files. Keep HTTPS access to `mirrors.ustc.edu.cn` available.
Timestamped backups sit next to the original files under
`/etc/apt/sources.list.d/`. A failed refresh leaves those sources intact.
Retry with the same revision after correcting network or clock problems.

Ansible sets `Asia/Shanghai` and installs the rebuild tools. It preserves
the installer bridge and ZFS pools, without a full upgrade or reboot.
The Talos image includes the QEMU guest agent. No host guest agent,
privileged monitoring binary or third-party web UI patch is required.

### Host diagnostics and SSH protection

Ansible installs `linux-cpupower` (including `turbostat`), `lm-sensors`
and `smartmontools`. It loads `msr` immediately and at boot. Use the
PVE console as root to check the available hardware readings.

```sh
cpupower frequency-info
turbostat --quiet --interval 1 --num_iterations 1
sensors
smartctl --scan
fail2ban-client status sshd
```

The Fail2ban SSH jail reads the system journal. Five failures from one
address within ten minutes trigger a ten-minute ban on TCP port 22 via
nftables. SSH authentication settings and firewall defaults stay unchanged.
If locked out, verify the source IP at the PVE console before using
`fail2ban-client set sshd unbanip <verified-IP>`. This jail does not
protect the web UI on port 8006.

## Guest connectivity

Allow DNS and clock synchronization from each guest. This Talos image
requests time.cloudflare.com. Check NTS key establishment (TCP 4460) and
NTP (UDP 123) on the guest network. The rebuild waits for synchronized time
on all three nodes before marking etcd bootstrap started.

The guests need outbound access to image registries, GitHub and release
assets, Talos Image Factory, package and Helm sources, COS and Cloudflare.
Test these paths from the server network. A proxy on the Mac covers only the Mac.
