# Three-node Proxmox lab

Use three k3s server nodes with embedded etcd. Attach a second NIC on each
guest to a Proxmox bridge with no physical port or gateway. Assign one
persistent address per node on this private network and use those addresses
for etcd, kubelet node addresses, and Flannel. Choose a private range that
does not overlap the LAN, VM networks, or Kubernetes Pod and Service ranges.
Keep the existing management NIC on DHCP for SSH and the application
NodePort. The management kubeconfig continues to use an SSH forward.

The lab uses the physical-LAN bridge `vmbr0` for DHCP and
the Proxmox bridge `vmbr1` for the private subnet `172.29.233.0/24`.

| VM | Guest | Private IP |
| --- | --- | --- |
| 100 | `k8s-gitops-lab` | `172.29.233.11` |
| 101 | `k8s-gitops-lab-101` | `172.29.233.12` |
| 102 | `k8s-gitops-lab-102` | `172.29.233.13` |

The private interface is `ens19` in these guests. Its address is configured
in `/etc/netplan/60-k8s-cluster.yaml`; the corresponding server settings are
in `/etc/rancher/k3s/config.yaml.d/10-node.yaml`.

All three VMs share a Proxmox host. Embedded etcd can maintain quorum after
one VM goes down, provided the other two remain healthy.

## Convert the existing server

1. Prepare both new guests from the cloud-init template. Give each guest
   its own node name and data disk, then verify the disk identity and mount
   it at `/data` by UUID. Verify connectivity between the private interfaces
   and make sure they have no default route.
2. Back up the existing datastore and server token securely. For SQLite,
   stop k3s and copy the server database directory and token before editing
   the config. Retain the original config and a separate copy of the smoke
   volume's marker.
3. On the existing server, configure `node-ip` and `advertise-address` to
   its private IP and set `flannel-iface` to its private NIC. Add
   `cluster-init: true` and restart k3s. Confirm that the original
   Kubernetes resources are present after conversion.
4. On each new server, use the same k3s release and shared settings. Set
   `server` to the first server's private HTTPS endpoint. Use a root-only
   join token file, with the path supplied through `token-file`. Configure
   that node's own private IP and Flannel interface. Start one new server
   at a time and verify readiness and etcd membership before adding the
   next. Keep token values outside Git and shell output.
5. Save an etcd snapshot after all three nodes are Ready. Check
   inter-node Pod networking and the management-LAN route.

See [embedded etcd conversion](https://docs.k3s.io/datastore/ha-embedded)
and [k3s backup and restore](https://docs.k3s.io/datastore/backup-restore).

## Install Longhorn and migrate the smoke volume

Prepare every storage node for the Longhorn V1 data engine. Enable the iSCSI
initiator and ensure the guest does not claim Longhorn volumes through
multipath. Check the [Longhorn node requirements](https://longhorn.io/docs/1.13.1/deploy/install/)
against each Ubuntu guest. Verify that `/data/longhorn` is on the data
disk and that the disk will be mounted before k3s starts.

Flux installs Longhorn from [the storage component](components/storage/).
The Longhorn default StorageClass and the manager's default replica setting
both specify one replica. A volume has a single copy of its data. If its
replica disk is lost, recovery requires an independent backup.

After the new `smoke-longhorn` PVC is bound, compare the current marker
over the LAN and apply [the migration Job](migrations/smoke-to-longhorn.yaml).
The Job copies the marker into the new volume while mounting the original
volume read-only. The smoke app initializes the marker once and serves it
without changing it. Wait for the Job to complete and then change the smoke
Deployment's claim to `smoke-longhorn` through Flux. Check the HTTP marker
again after the cutover and after recreating the Pod. Keep the original PVC
available for rollback until the cutover has been accepted.

Verify the live Longhorn volume's replica count and attachment, the PV's
CSI driver, and the default StorageClass. The old local-path class can
remain available for existing claims after removing its default annotation.
