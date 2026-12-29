#!/usr/bin/env bash
# Isolated first-boot rehearsal. No real cluster identity or physical disks.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${TALOS_IMAGE:?Set TALOS_IMAGE to the pinned nocloud.raw.xz}"
read -r sha _ _ < <(awk '$2=="nocloud.raw.xz"' infrastructure/proxmox/rebuild/artifacts.tsv)
printf '%s  %s\n' "$sha" "$TALOS_IMAGE" | shasum -a 256 -c -
work=$(mktemp -d)
pid=
cleanup() {
    if [[ -n "$pid" ]]; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" || true
    fi
    rm -r "$work"
}
trap cleanup EXIT
python3 infrastructure/talos/render.py "$work/config"
python3 scripts/verify-talos.py "$work/config"
xz -dc "$TALOS_IMAGE" > "$work/system.raw"
python3 - "$work" <<'PY'
from pathlib import Path
import sys
for name, gib in [('system', 32), ('data', 200)]:
    with (Path(sys.argv[1]) / (name + '.raw')).open('ab') as disk:
        disk.truncate(gib * 1024**3)
PY
sim() {
    talosctl --talosconfig "$work/config/talosconfig" -e "127.0.0.1:$port" -n "$ip" "$@"
}
while read -r vm name order <&3; do
    ip="172.29.233.$((vm - 89))"
    port=$((55000 + vm - 100))
    iso="$work/$vm.iso"
    if command -v genisoimage >/dev/null; then
        (cd "$work/config/$vm" && genisoimage -quiet -o "$iso" -V cidata -r -J user-data meta-data network-config)
    else
        hdiutil makehybrid -iso -joliet -default-volume-name cidata -o "$iso" "$work/config/$vm"
    fi
    qemu-system-x86_64 -machine pc,accel=tcg -cpu max -m 8192 -smp 4 -display none -snapshot \
        -serial "file:$work/console" -monitor none -no-reboot -device virtio-scsi-pci,id=scsi0 \
        -drive "file=$work/system.raw,format=raw,if=none,id=os" \
        -device "scsi-hd,drive=os,bus=scsi0.0,serial=LABOS$vm,bootindex=1" \
        -drive "file=$work/data.raw,format=raw,if=none,id=vol" \
        -device "virtio-blk-pci,drive=vol,serial=LABDATA$vm" -cdrom "$iso" \
        -netdev "user,id=lan,restrict=on,net=192.168.2.0/24,dhcpstart=192.168.2.$vm" \
        -device "virtio-net-pci,netdev=lan,mac=02:29:23:30:00:0$((order-1))" \
        -netdev "user,id=back,restrict=on,net=172.29.233.0/24,hostfwd=tcp:127.0.0.1:$port-$ip:50000" \
        -device "virtio-net-pci,netdev=back,mac=02:29:23:30:01:0$((order-1))" 3<&- &
    pid=$!
    deadline=$((SECONDS+360))
    until sim get mounts u-longhorn -o json 2>/dev/null |
        jq -e '.spec.target=="/var/mnt/longhorn" and .spec.filesystemType=="xfs"' >/dev/null; do
        kill -0 "$pid"
        if (( SECONDS > deadline )); then echo "No XFS mount on $name" >&2; exit 1; fi
        sleep 5
    done
    sim get disks -o json | jq -se --arg serial "LABDATA$vm" 'any(.[]; .spec.serial==$serial)' >/dev/null
    sim get nodeip kubelet -o json | jq -e --arg ip "$ip" '.spec.addresses==[$ip]' >/dev/null
    sim get addresses -o json | jq -se --arg addr "192.168.2.$vm/24" 'any(.[]; .spec.address==$addr)' >/dev/null
    sim get nodename | grep -w "$name"
    echo "$name passed isolated boot, IP and XFS checks"
    kill "$pid"
    wait "$pid" || true
    pid=
done 3< infrastructure/proxmox/pve/vm-autostart.tsv
