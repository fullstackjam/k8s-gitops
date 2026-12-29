#!/usr/bin/env bash
set -euo pipefail
umask 077

cd "$(dirname "$0")/../../.."
root=$PWD
rebuild=$root/infrastructure/proxmox/rebuild
inventory=$root/infrastructure/proxmox/pve/vm-autostart.tsv
repository=https://github.com/fullstackjam/k8s-gitops
branch=master
snapshot=latest
seed=
activate=0
plan=0
stage=all

die() { printf '%s\n' "$*" >&2; exit 1; }
usage() {
    printf 'Usage: bash infrastructure/proxmox/rebuild/up.sh --seed DIR [--branch BRANCH] [--snapshot ID] [--activate]\n'
    printf '       bash infrastructure/proxmox/rebuild/up.sh --plan\n'
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --seed|--branch|--snapshot|--stage)
            [ "$#" -ge 2 ] || die "Missing value for $1"
            case "$1" in
                --stage) stage=$2 ;;
                --seed) seed=$2 ;;
                --branch) branch=$2 ;;
                --snapshot) snapshot=$2 ;;
            esac
            shift
            ;;
        --activate) activate=1 ;;
        --plan) plan=1 ;;
        --help) usage; exit 0 ;;
        *) usage >&2; die "Unknown option: $1" ;;
    esac
    shift
done

mac() { printf '02:29:23:30:0%s:%02d' "$1" "$(($2 - 100))"; }
guest_ip() { printf '172.29.233.%s' "$(($1 - 89))"; }
if [ "$plan" -eq 1 ]; then
    printf 'PVE pve / local-zfs / existing LAN bridge vmbr0 / isolated bridge vmbr1 (172.29.233.1/24)\n'
    while read -r vmid name order; do
        printf '%s %s %s management %s DHCP 4 vCPU / 8 GiB / 32+200 GiB / autostart order %s\n' "$vmid" "$name" "$(guest_ip "$vmid")" "$(mac 0 "$vmid")" "$order"
    done < "$inventory"
    printf 'Talos + etcd VIP 172.29.233.10 -> Cilium + Hubble -> Longhorn -> COS restore -> Flux apps -> LAN checks -> optional public activation\n'
    exit 0
fi

[ "$(id -u)" -eq 0 ] && [ "$(hostname -s)" = pve ] || die "Run as root on the standalone PVE node pve."
[ -n "$seed" ] && [ -d "$seed" ] || die "Supply the secured recovery input directory with --seed."
seed=$(realpath "$seed")
[ "$(stat -c '%u:%a' "$seed")" = 0:700 ] || die "The seed directory must be root-owned with mode 0700."
case "$stage" in all|infrastructure|bootstrap|recover) ;; *) die "Unknown stage." ;; esac
for file in ssh.pub backup.env secrets.json kuma-users.json platform.json; do
    [ -f "$seed/$file" ] && [ ! -L "$seed/$file" ] || die "Missing regular seed file: $file"
done
git check-ref-format --branch "$branch" >/dev/null
[ "$snapshot" = latest ] || [[ "$snapshot" =~ ^[a-f0-9]{8,64}$ ]] || die "Invalid COS snapshot ID."
[ -z "$(git status --porcelain --untracked-files=no)" ] || die "Use a clean checkout."
for tool in pvesh pvesm qm ip git sha256sum flock; do
    command -v "$tool" >/dev/null || die "Missing host command: $tool"
done
[ "$(uname -m)" = x86_64 ] || die "The VM inventory requires an x86-64 PVE host."
grep -qw avx /proc/cpuinfo || die "VM 101 requires AVX."
ip link show vmbr0 >/dev/null
pvesm status --storage local-zfs | awk '$1 == "local-zfs" && $3 == "active" { ok=1 } END {exit !ok}'
revision=$(git rev-parse HEAD)
remote=$(git ls-remote --exit-code "$repository" "refs/heads/$branch" | cut -f1)
[ "$remote" = "$revision" ] || die "Checkout must match the published branch $branch."

state=/var/lib/cloudlab-talos
install -d -m 0700 "$state"
exec 9>"$state/run.lock"
flock -n 9 || die "A rebuild is already running."
while read -r vmid name order <&3; do
    if [ -e "/etc/pve/qemu-server/$vmid.conf" ] || [ -e "/etc/pve/lxc/$vmid.conf" ]; then
        [ -s "$state/config/secrets.yaml" ] && [ -f "$state/$vmid.owned" ] ||
            die "VM $vmid has no matching Talos provisioning state."
        config=$(qm config "$vmid" --current 1)
        if ! grep -Fqi "net0: virtio=$(mac 0 "$vmid"),bridge=vmbr0" <<< "$config" ||
            ! grep -Fqi "net1: virtio=$(mac 1 "$vmid"),bridge=vmbr1" <<< "$config" ||
            ! grep -Fxq "name: $name" <<< "$config" ||
            ! grep -Fxq 'tags: cloudlab-talos' <<< "$config" ||
            ! grep -Eq "^virtio0: local-zfs:.*,serial=LABDATA$vmid(,|$)" <<< "$config"; then
            die "VM $vmid already exists outside this rebuild or its data disk has drifted."
        fi
    fi
done 3< "$inventory"

for tool in curl jq restic python3 genisoimage xz python-yaml; do
    if [ "$tool" = python-yaml ]; then
        if python3 -c 'import yaml' >/dev/null 2>&1; then continue; fi
    fi
    if ! command -v "$tool" >/dev/null; then
        debian_sources=/etc/apt/sources.list.d/debian.sources
        [ -s "$debian_sources" ] || die "Configure the Debian base package sources before rebuilding."
        apt_options=(-o "Dir::Etc::sourcelist=$debian_sources" -o 'Dir::Etc::sourceparts=-')
        apt-get "${apt_options[@]}" update
        DEBIAN_FRONTEND=noninteractive apt-get "${apt_options[@]}" install -y \
            ca-certificates curl jq genisoimage python3 python3-yaml restic xz-utils
        break
    fi
done

install -d -m 0700 "$state/artifacts" "$state/restore"
backup_id=$(python3 "$rebuild/recovery.py" prepare "$seed" "$state/restore" "$snapshot")
printf 'Selected COS snapshot %s\n' "$backup_id"
while read -r checksum file url; do
    target=$state/artifacts/$file
    if ! printf '%s  %s\n' "$checksum" "$target" | sha256sum --check --status; then
        [ "$stage" = all ] || [ "$stage" = infrastructure ] || die "Run infrastructure to retrieve $file."
        curl --fail --location --retry 2 --connect-timeout 15 --max-time 1800 "$url" -o "$target.incoming"
        printf '%s  %s\n' "$checksum" "$target.incoming" | sha256sum --check --status
        mv "$target.incoming" "$target"
    fi
done < "$rebuild/artifacts.tsv"

if ! ip link show vmbr1 >/dev/null 2>&1; then
    [ ! -e /etc/network/interfaces.new ] || die "Resolve pending PVE network changes before creating vmbr1."
    pvesh create /nodes/pve/network --iface vmbr1 --type bridge --cidr 172.29.233.1/24 --autostart 1
    pvesh set /nodes/pve/network
fi
ip -4 -o addr show dev vmbr1 | awk '$4=="172.29.233.1/24" { found=1 } END {exit !found}' ||
    die "vmbr1 must be the isolated host-to-guest bridge at 172.29.233.1/24."
pvesh get /nodes/pve/network/vmbr1 --output-format json | jq -e '
    .type == "bridge" and ((.bridge_ports // "none") == "none" or .bridge_ports == "")
    and (.gateway // "") == ""' >/dev/null || die "vmbr1 must have no physical bridge port or gateway."

tools=$state/artifacts
export PATH="$tools:$PATH" TALOSCONFIG="$state/config/talosconfig" KUBECONFIG="$state/kubeconfig"
chmod 0700 "$tools/talosctl" "$tools/kubectl"
tar -xzf "$tools/helm.tar.gz" -C "$tools" --strip-components=1 linux-amd64/helm
chmod 0700 "$tools/helm"

if [ "$stage" = all ] || [ "$stage" = infrastructure ]; then
    python3 "$root/infrastructure/talos/render.py" "$state/config"
    iso_dir=/var/lib/vz/template/iso
    install -d "$iso_dir"
    while read -r vmid name order <&3; do
        iso=cloudlab-talos-$vmid.iso
        if [ ! -e "/etc/pve/qemu-server/$vmid.conf" ]; then
            [ ! -f "$state/$vmid.owned" ] || die "VM $vmid disappeared. Refusing to replace an etcd member."
            [ ! -e "$iso_dir/$iso" ] || die "Existing NoCloud media for $vmid. Check for an interrupted installation."
            [ "$(pvesm path "local:iso/$iso")" = "$iso_dir/$iso" ] || die "Expected standard local ISO storage."
            (cd "$state/config/$vmid" && genisoimage -quiet -o "$iso_dir/$iso" -V cidata -r -J user-data meta-data network-config)
            chmod 0600 "$iso_dir/$iso"
            xz -dc "$tools/nocloud.raw.xz" > "$state/nocloud.raw"
            echo "CHANGED: provisioning $name"
            # Talos exposes the exact serial for virtio-blk. QEMU SCSI can expose only a by-id link.
            qm create "$vmid" --name "$name" --tags cloudlab-talos --cores 4 --memory 8192 --balloon 0 \
                --ostype l26 --cpu host --scsihw virtio-scsi-single --agent enabled=1 \
                --scsi0 "local-zfs:0,import-from=$state/nocloud.raw,serial=LABOS$vmid" \
                --virtio0 "local-zfs:200,serial=LABDATA$vmid" --ide2 "local:iso/$iso,media=cdrom" \
                --boot order=scsi0 --net0 "virtio=$(mac 0 "$vmid"),bridge=vmbr0" \
                --net1 "virtio=$(mac 1 "$vmid"),bridge=vmbr1"
            rm "$state/nocloud.raw"
            touch "$state/$vmid.owned"
        fi
        if ! qm config "$vmid" --current 1 | grep -E "^scsi0: .*size=32G(,|$)" >/dev/null; then
            qm resize "$vmid" scsi0 32G
        fi
    done 3< "$inventory"
    sh "$root/infrastructure/proxmox/pve/vm-autostart.sh" --apply
    while read -r vmid name order <&3; do
        if [ "$(qm status "$vmid")" != "status: running" ]; then qm start "$vmid"; fi
    done 3< "$inventory"
fi
[ "$stage" != infrastructure ] || exit 0

kube() { kubectl --kubeconfig "$state/kubeconfig" "$@"; }
poll() {
    local attempts=$1 i
    shift
    for ((i=0; i<attempts; i++)); do
        if "$@"; then return 0; fi
        sleep 5
    done
    die "Timed out waiting for $*"
}
talos() {
    local ip=$1
    shift
    timeout 30 talosctl --endpoints "$ip" --nodes "$ip" "$@"
}
volume_ready() {
    local status
    status=$(talos "$1" get volumestatus u-longhorn -o json) || return 1
    if jq -e '.spec.phase == "failed"' <<< "$status" >/dev/null; then
        die "Longhorn volume on $1 failed: $(jq -r '.spec.errorMessage' <<< "$status"). Check virtio0 serial."
    fi
    jq -e '.spec.phase == "ready" and .spec.filesystem == "xfs"' <<< "$status" >/dev/null || return 1
    talos "$1" get mounts u-longhorn -o json |
        jq -e '.spec.target == "/var/mnt/longhorn" and .spec.filesystemType == "xfs"' >/dev/null
}
network_ready() {
    local ip=$1 vmid=$2
    talos "$ip" get addresses -o json |
        jq -se --arg lan "192.168.2.$vmid/24" --arg backend "$ip/24" '
            any(.[]; .spec.address == $lan) and any(.[]; .spec.address == $backend)' >/dev/null || return 1
    talos "$ip" get nodeip kubelet -o json |
        jq -e --arg ip "$ip" '.spec.addresses == [$ip]' >/dev/null
}
clock_ready() {
    talos "$1" get timestatus -o json | jq -e '.spec.synced == true' >/dev/null
}
if [ "$stage" != recover ]; then
    while read -r vmid name order <&3; do
        ip=$(guest_ip "$vmid")
        poll 60 talos "$ip" version
        poll 48 volume_ready "$ip"
        poll 36 network_ready "$ip" "$vmid"
        poll 60 clock_ready "$ip"
    done 3< "$inventory"
    if [ ! -f "$state/bootstrap-complete" ]; then
        [ ! -e "$state/bootstrap-started" ] ||
            die "Previous bootstrap outcome unknown. Check etcd membership before retrying."
        touch "$state/bootstrap-started"
        talos "$(guest_ip 100)" bootstrap
        mv "$state/bootstrap-started" "$state/bootstrap-complete"
        echo "CHANGED: bootstrapped etcd"
    fi
    poll 48 talos "$(guest_ip 100)" kubeconfig "$state/kubeconfig" --merge=false --force
    poll 60 kube --request-timeout=5s get --raw=/readyz
    helm upgrade --install cilium "$tools/cilium.tgz" -n kube-system \
        -f "$root/infrastructure/talos/cilium.yaml" --wait --timeout 15m
    kube -n kube-system rollout status daemonset/cilium --timeout=480s
    kube -n kube-system rollout status deployment/hubble-relay --timeout=300s
fi
[ -s "$state/kubeconfig" ] || die "Bootstrap Talos first."
while read -r vmid name order <&3; do
    kube wait --for=create "node/$name" --timeout=180s
    kube wait --for=condition=Ready "node/$name" --timeout=180s
    [ "$(kube get node "$name" -o 'jsonpath={.status.addresses[?(@.type=="InternalIP")].address}')" = "$(guest_ip "$vmid")" ] ||
        die "$name has the wrong Kubernetes IP"
done 3< "$inventory"
[ "$stage" != bootstrap ] || exit 0

# shellcheck source=infrastructure/proxmox/rebuild/cluster.sh
source "$rebuild/cluster.sh"
