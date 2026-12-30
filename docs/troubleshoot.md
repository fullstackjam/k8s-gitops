# Diagnose a failure

Keep a private log of the failed stage and time. Redact access tokens,
kubeconfigs, backup contents and plan details before sharing diagnostics.

## Before installation

| Symptom | Check and next action |
| --- | --- |
| Missing reference | Run `make credentials`. Restore the complete private reference index. Check 1Password access separately |
| Source API connection refused | Verify the original loopback port and source SSH forward. Do not point backup at the new API |
| Existing seed cannot decrypt | Recover the matching age identity. Preserve the original ciphertext |
| No matching COS snapshot | Check the repository, backup host and tag, retention and snapshot ID. Stop before erasure |
| State backend denied | Check dedicated state references, regional bucket name, listing permission, object prefix and tag lock access. Never substitute the backup user |
| State locked | Find the active Terraform process and wait for it. Verify ownership before considering manual recovery |
| Cloudflare permission error | Distinguish route discovery from the account token provisioner. Check account and zone ownership |
| Tunnel or CNAME mismatch | Stop the plan. Compare DNSControl with the existing Tunnel and investigate any origin drift |
| Host fingerprint changed | Verify the new key through the physical console before updating the specific known-host entry |

## During provisioning

On a cold cluster, Flux allows 45 minutes for the data applications.
The rebuild waits up to 55 minutes for this component and 25 minutes for
each other component in the LAN recovery loop. A timeout stops activation.
Inspect the reported component and Pending pods. Use
`kubectl -n <namespace> describe pod <pod>` to distinguish image download
progress from registry authorization errors or volume attachment failures.
Check registry access from the guest network before retrying.

Keep `/var/lib/cloudlab-talos`, the three NoCloud ISOs and the encrypted
seed intact. Do not delete ownership files to force a second run.

| Symptom | Decision |
| --- | --- |
| Doctor rejects existing VM IDs | Expected after provisioning begins. Check ownership and the completed stages on PVE. Never retag old guests to pass the guard |
| No guest lease | Check vmbr0 uplink, reservations and competing DHCP servers. Match net0 MACs to the network table |
| network_ready timeout | Confirm .100–.102 DHCP leases and matching private .11–.13 addresses. Check the kubelet NodeIP before bootstrap |
| clock_ready timeout | Check guest DNS, default gateway and access to time.cloudflare.com for NTS and NTP. Restore time sync before retrying |
| Private Talos API unreachable | Inspect vmbr1 and net1 on PVE. It must have no external port or gateway. The guests have no SSH |
| Data volume not Ready | Verify virtio0 serial LABDATA100, LABDATA101 or LABDATA102. Stop before formatting or replacing disks |
| Bootstrap outcome unknown | Inspect etcd membership first. Do not repeat bootstrap, delete the marker or initialize another member blindly |
| Restore already recorded | Compare the cos-recovery ConfigMap with the chosen snapshot. Never overwrite a working cluster to change snapshots |
| 443 or 30444 fails | Check the pinned destination and WireGuard routes, client trust, Cilium announcement, certificate status and the DNS-01 challenge |
| Tunnel public check fails | Inspect connector readiness and compare whoami with the new pod. Keep old writers stopped until the active origin is established |

After a correctable failure, use `make rebuild` only if the Terraform outputs
already exist. Otherwise inspect a fresh plan before repeating `make up`.
Do not advance to activation just to get past an error.

## Read-only checks on the new PVE host

```sh
export PATH=/var/lib/cloudlab-talos/artifacts:$PATH
export TALOSCONFIG=/var/lib/cloudlab-talos/config/talosconfig
export KUBECONFIG=/var/lib/cloudlab-talos/kubeconfig
talosctl -e 172.29.233.11 -n 172.29.233.11 get addresses
talosctl -e 172.29.233.11 -n 172.29.233.11 get nodeip kubelet
talosctl -e 172.29.233.11 -n 172.29.233.11 get timestatus
talosctl -e 172.29.233.11 -n 172.29.233.11 get disks
talosctl -e 172.29.233.11 -n 172.29.233.11 get mounts u-longhorn
talosctl -e 172.29.233.11 -n 172.29.233.11 etcd members
talosctl -e 172.29.233.11 -n 172.29.233.11,172.29.233.12,172.29.233.13 get volumestatus u-longhorn
kubectl get nodes -o wide
kubectl get kustomizations,helmreleases -A
kubectl get certificates,challenges -A
kubectl -n longhorn-system get volumes.longhorn.io
```

Before bootstrap, the kubeconfig may not exist. Use only checks appropriate
to the completed stage. If recovery would destroy existing data, return to
the [rollback decision](recovery.md#if-the-replacement-fails).
