#!/bin/sh
set -eu

mode=${1:---check}
case "$mode" in
    --check|--apply) ;;
    *) printf 'Usage: %s [--check|--apply]\n' "$0" >&2; exit 2 ;;
esac
if [ "$#" -gt 1 ]; then
    printf 'Usage: %s [--check|--apply]\n' "$0" >&2
    exit 2
fi

if [ "$(hostname -s)" != pve ]; then
    printf 'Run this command on the Proxmox node pve.\n' >&2
    exit 1
fi
inventory=$(dirname "$0")/vm-autostart.tsv

get_settings() {
    config=$(qm config "$1" --current 1) || return 1
    if ! printf '%s\n' "$config" | grep -Fxq "name: $2" ||
        printf '%s\n' "$config" | grep -Fxq 'template: 1'; then
        printf 'VM %s is not the expected guest %s.\n' "$1" "$2" >&2
        return 1
    fi
    printf '%s\n' "$config" | awk '
        /^onboot: / { onboot = $2 }
        /^startup: / { startup = $2 }
        END { print (onboot == "" ? "0" : onboot), (startup == "" ? "unset" : startup) }
    '
}

# Check every VM identity before updating any VM.
while read -r vmid vm_name startup_order; do
    get_settings "$vmid" "$vm_name" >/dev/null
done < "$inventory"

drift=0
while read -r vmid vm_name startup_order; do
    expected="1 order=$startup_order"
    current=$(get_settings "$vmid" "$vm_name")
    if [ "$current" != "$expected" ] && [ "$current" != "1 $startup_order" ]; then
        if [ "$mode" = --apply ]; then
            qm set "$vmid" --onboot 1 --startup "order=$startup_order"
            current=$(get_settings "$vmid" "$vm_name")
        fi
    fi
    if [ "$current" = "$expected" ] || [ "$current" = "1 $startup_order" ]; then
        printf 'VM %s (%s): onboot=1, order=%s\n' "$vmid" "$vm_name" "$startup_order"
    else
        printf 'VM %s (%s): current %s, expected %s\n' "$vmid" "$vm_name" "$current" "$expected" >&2
        drift=1
    fi
done < "$inventory"
exit "$drift"
