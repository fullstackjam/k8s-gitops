# Talos cluster operations

Use the PVE console or an authenticated SSH session on the host.

```sh
export PATH=/var/lib/cloudlab-talos/artifacts:$PATH
export TALOSCONFIG=/var/lib/cloudlab-talos/config/talosconfig
export KUBECONFIG=/var/lib/cloudlab-talos/kubeconfig
talosctl -e 172.29.233.11 -n 172.29.233.11 etcd members
talosctl -e 172.29.233.11 -n 172.29.233.11,172.29.233.12,172.29.233.13 get volumestatus u-longhorn
kubectl get nodes -o wide
kubectl -n longhorn-system get volumes.longhorn.io
kubectl get kustomizations -A
kubectl top nodes
```

Each control-plane guest also schedules workloads. The nodes share one
host. The VIP can move when a guest stops. A host outage stops all three.
Maintain one member at a time. Check quorum, node readiness and every
attached Longhorn volume before the next reboot. A single replica and
MongoDB placement can cause downtime. Use Talos upgrades with an Image
Factory installer built from the [same extensions](schematic.yaml).
The rebuild command does not upgrade running Talos machines or replace
their boot media.

## Recovery boundaries

Keep the Talos identity and an etcd snapshot off the host in encrypted
storage. The [application backup](../../kubernetes/operations.md) contains neither.
Create a protected snapshot on PVE before upgrades.

```sh
umask 077
talosctl -e 172.29.233.11 -n 172.29.233.11 etcd snapshot /var/lib/cloudlab-talos/etcd.snapshot
```

Bootstrap runs once on 172.29.233.11. If a request is interrupted, inspect
`etcd members` first. A leftover `bootstrap-started` in the state directory
blocks automatic retries. After confirming a healthy cluster, reconcile
that marker to `bootstrap-complete`. If etcd is unhealthy, follow the
[Talos recovery guide](https://docs.siderolabs.com/) before continuing.
Never bootstrap an existing member as a new cluster.

Talos provisions only the dedicated non-system disk with the expected
serial. The volume named `u-longhorn` must reach Ready on every node
before storage deployment. The filesystem is XFS at `/var/mnt/longhorn`.
