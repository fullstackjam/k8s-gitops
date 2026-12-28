#!/usr/bin/env bash
set -euo pipefail
umask 077

cd "$(dirname "$0")/../.."
root=$PWD
rebuild=$root/proxmox/rebuild
inventory=$root/proxmox/pve/vm-autostart.tsv
repository=https://github.com/fullstackjam/k8s-gitops
branch=master
snapshot=latest
seed=
activate=0
plan=0
stage=all

die() { printf '%s\n' "$*" >&2; exit 1; }
usage() {
    printf 'Usage: bash proxmox/rebuild/up.sh --seed DIR [--branch BRANCH] [--snapshot ID] [--activate]\n'
    printf '       bash proxmox/rebuild/up.sh --plan\n'
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --seed|--branch|--snapshot|--stage)
            [ "$#" -ge 2 ] || die "Missing value for $1"
            case "$1" in
    \
            --stage) stage=$2 ;;
    \
            --seed) seed=$2 ;;
    \
            --branch) branch=$2 ;;
    \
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

guest_ip() { printf '172.29.233.%s' "$(($1 - 89))"; }
if [ "$plan" -eq 1 ]; then
    printf 'PVE pve / local-zfs / existing LAN bridge vmbr0 / isolated bridge vmbr1 (172.29.233.1/24)\n'
    while read -r vmid name order; do
        printf '%s %s %s 4 vCPU / 8 GiB / 32+200 GiB / autostart order %s\n' "$vmid" "$name" "$(guest_ip "$vmid")" "$order"
    done < "$inventory"
    printf 'k3s embedded etcd -> Longhorn -> COS restore -> Flux apps -> LAN checks -> optional public activation\n'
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

state=/var/lib/k8s-gitops-rebuild
install -d -m 0700 "$state"
exec 9>"$state/run.lock"
flock -n 9 || die "A rebuild is already running."
while read -r vmid name order <&3; do
    if [ -e "/etc/pve/qemu-server/$vmid.conf" ] || [ -e "/etc/pve/lxc/$vmid.conf" ]; then
        config=$(qm config "$vmid" --current 1)
        if ! grep -Fxq "name: $name" <<< "$config" ||
            ! grep -Fxq 'tags: cloudlab-rebuild' <<< "$config" ||
            ! grep -Eq "^scsi1: local-zfs:.*,serial=LABDATA$vmid(,|$)" <<< "$config"; then
            die "VM $vmid already exists outside this rebuild or its data disk has drifted."
        fi
    fi
done 3< "$inventory"

for tool in curl jq restic ssh ssh-keygen python3; do
    if ! command -v "$tool" >/dev/null; then
        debian_sources=/etc/apt/sources.list.d/debian.sources
        [ -s "$debian_sources" ] || die "Configure the Debian base package sources before rebuilding."
        apt_options=(-o "Dir::Etc::sourcelist=$debian_sources" -o 'Dir::Etc::sourceparts=-')
        apt-get "${apt_options[@]}" update
        DEBIAN_FRONTEND=noninteractive apt-get "${apt_options[@]}" install -y \
            ca-certificates curl jq openssh-client python3 restic
        break
    fi
done

install -d -m 0700 "$state/artifacts" "$state/restore"
backup_id=$(python3 "$rebuild/recovery.py" prepare "$seed" "$state/restore" "$snapshot")
printf 'Selected COS snapshot %s\n' "$backup_id"
if [ "$stage" = all ] || [ "$stage" = infrastructure ]; then
while read -r checksum file url; do
    target=$state/artifacts/$file
    if ! printf '%s  %s\n' "$checksum" "$target" | sha256sum --check --status; then
        curl --fail --location --retry 2 --connect-timeout 15 --max-time 1800 "$url" -o "$target.incoming"
        printf '%s  %s\n' "$checksum" "$target.incoming" | sha256sum --check --status
        mv "$target.incoming" "$target"
    fi
done < "$rebuild/artifacts.tsv"
fi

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

[ -f "$state/guest-key" ] || ssh-keygen -q -t ed25519 -N '' -f "$state/guest-key"
{ cat "$state/guest-key.pub"; printf '\n'; cat "$seed/ssh.pub"; } > "$state/authorized.pub"
ssh_options=(-i "$state/guest-key" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new
             -o "UserKnownHostsFile=$state/known_hosts" -o ConnectTimeout=5 -o ServerAliveInterval=15)
guest() {
    local vmid=$1 command
    shift
    printf -v command '%q ' "$@"
    # The local Bash escaping preserves argument boundaries on the guest.
    # shellcheck disable=SC2029
    ssh "${ssh_options[@]}" "ubuntu@$(guest_ip "$vmid")" "$command"
}
kube() { guest 100 sudo /usr/local/bin/k3s kubectl "$@"; }
poll() {
    local attempts=$1 i
    shift
    for ((i=0; i<attempts; i++)); do
        if "$@"; then return 0; fi
        sleep 5
    done
    die "Timed out waiting for $*"
}
while read -r vmid name order <&3; do
    if [ ! -e "/etc/pve/qemu-server/$vmid.conf" ]; then
        cpu=x86-64-v2-AES
        [ "$vmid" != 101 ] || cpu=x86-64-v3
        [ "$stage" = all ] || [ "$stage" = infrastructure ] || die "Missing VM $vmid."
        echo "CHANGED: provisioning VM $vmid"
        qm create "$vmid" --name "$name" --tags cloudlab-rebuild --cores 4 --memory 8192 --balloon 0 \
            --ostype l26 --cpu "$cpu" --scsihw virtio-scsi-single \
            --scsi0 "local-zfs:0,import-from=$state/artifacts/noble-server-cloudimg-amd64.img" \
            --scsi1 "local-zfs:200,serial=LABDATA$vmid" --ide2 local-zfs:cloudinit --boot order=scsi0 \
            --net0 virtio,bridge=vmbr0 --net1 virtio,bridge=vmbr1 \
            --ipconfig0 ip=dhcp --ipconfig1 "ip=$(guest_ip "$vmid")/24" --ciuser ubuntu \
            --sshkeys "$state/authorized.pub" --ciupgrade 0 --agent enabled=1
    fi
    if ! qm config "$vmid" --current 1 | grep -E "^scsi0: .*size=32G(,|$)" >/dev/null; then
        qm resize "$vmid" scsi0 32G
    fi
done 3< "$inventory"
sh "$root/proxmox/pve/vm-autostart.sh" --apply
while read -r vmid name order <&3; do
    if [ "$(qm status "$vmid")" != "status: running" ]; then qm start "$vmid"; fi
done 3< "$inventory"

[ "$stage" != infrastructure ] || exit 0

while read -r vmid name order <&3; do
    poll 36 guest "$vmid" true
    guest "$vmid" install -d -m 0700 /home/ubuntu/.cloudlab-rebuild
    if guest "$vmid" sudo test -f /etc/systemd/system/k3s.service &&
        guest "$vmid" sudo systemctl is-enabled --quiet k3s; then
        guest "$vmid" sudo systemctl start k3s
    else
        [ "$stage" != recover ] || die "Missing k3s on $vmid."
        echo "CHANGED: installing k3s on $vmid"
        tar -cf - -C "$root/proxmox" host -C "$rebuild" guest.sh k3s.service \
            -C "$state/artifacts" k3s k3s-airgap-images-amd64.tar.zst |
            guest "$vmid" tar -xf - -C /home/ubuntu/.cloudlab-rebuild
        if [ "$vmid" != 100 ]; then
            guest 100 sudo cat /data/k3s/server/server/token |
                guest "$vmid" sudo sh -ec 'umask 077; mkdir -p /etc/rancher/k3s; cat > /etc/rancher/k3s/join-token'
        fi
        guest "$vmid" sudo timeout 600 bash /home/ubuntu/.cloudlab-rebuild/guest.sh "$vmid" "$(guest_ip "$vmid")"
    fi
    if [ "$vmid" = 100 ]; then poll 36 kube --request-timeout=4s get --raw=/readyz; fi
done 3< "$inventory"

while read -r vmid name order <&3; do
    kube wait --for=create "node/$name" --timeout=180s
    kube wait --for=condition=Ready "node/$name" --timeout=180s
done 3< "$inventory"
kube label node k8s-gitops-lab-101 lab.k8s-gitops/avx=true --overwrite

[ "$stage" != bootstrap ] || exit 0

# shellcheck source=proxmox/rebuild/cluster.sh
source "$rebuild/cluster.sh"
