# Install and activate

Run on the workstation in the [prepared shell](prepare.md). Confirm the
original cluster is isolated and the pinned snapshot is available.
Use the same branch, commit, host, recovery directory and snapshot for retries.

## Install once

```sh
make doctor
make plan
make up
```

Doctor checks a **fresh** host. Once VM IDs exist, use the retry procedure
instead. Review the actual Terraform prompt again. Decline if an existing
route or resource would change. The command creates infrastructure and
restores data. The public Tunnel and scheduled backups stay off by default.

| Stage | Expected result |
| --- | --- |
| Preflight | Clean checkout at the published revision, readable recovery inputs, expected host and bridges |
| Terraform | Adopt the existing Tunnel, preserve its ingress and public records, manage two DNS tokens |
| Host preparation | Validate signed mirrors, disable enterprise feeds, install prerequisites and set the timezone |
| Infrastructure | Check COS exports, verify artifact hashes, create isolated vmbr1 and three guests with ordered autostart |
| Bootstrap | Check Talos API, both addresses, clock sync and XFS on virtio0, initialize etcd once, install Cilium and Hubble |
| Recover | Prepare Longhorn and Secrets, restore MongoDB and Kuma, check authenticated Health reads and reconcile Flux |

The final Ansible task initializes [Kanidm and Dex](services.md#kanidm-accounts-and-dex).
Have write access to 1Password Dev available before starting.

Flux is initially pinned to the installation commit. After recovery it follows
the selected branch. Never merge or redirect that branch during the outage.

## Verify before publishing

```sh
make verify
export KUBECONFIG="$K8S_GITOPS_HOME/talos.yaml"
kubectl get nodes -o wide
kubectl -n flux-system get gitrepository proxmox-lab
kubectl -n cloudlab-lab get configmap cos-recovery -o jsonpath='{.data.snapshot}'
kubectl -n longhorn-system get volumes.longhorn.io
```

Compare the reported snapshot with the recorded ID. Expect three Ready nodes
with private IPs .11, .12 and .13. Inspect attached volumes and the selected
Flux revision. A pending public connector is expected before activation.
The smoke test checks non-public Flux dependencies, certificates, Cilium,
Hubble Relay, bound Longhorn claims, single-replica volume health, the recovery marker, the ingress VIP, five LAN endpoints, Loki and Alloy.

Check recent Kuma history and a known Health data point against your record.
For private Kuma access, run
`kubectl -n cloudlab-lab port-forward service/uptime-kuma 3001:3001`
and open http://localhost:3001. Stop the forward after checking. Review remaining [manual application steps](services.md).
Avoid sending real production writes during acceptance.

## Activate once

Confirm the previous connector, application writers and old backup timer
are stopped. The flag below is your assertion of that condition. The
workstation cannot inspect a powered-off source.

```sh
make activate OLD_OFFLINE=1
```

The command reruns LAN verification and the guarded rebuild stages using
existing Terraform outputs. It installs the connector credential, checks the
public whoami response against the replacement pod, enables the PVE backup
timer and verifies public Flux readiness. If activation fails, inspect both
the connector and timer before retrying. Partial activation is possible.

Test the five public endpoints from outside the LAN. Resume producers once
and check the next Health upload. Confirm alert delivery and the first new
COS snapshot. Record its timestamp and ID. Close the private tunnel when done.

```sh
make disconnect
unset KUBECONFIG
```
