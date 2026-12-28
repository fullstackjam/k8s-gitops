#!/bin/sh
set -eu

if [ "$#" -ne 2 ]; then
    printf 'Usage: %s LAN_CIDR GATEWAY\n' "$0" >&2
    exit 2
fi

lan_cidr=$1
gateway=$2

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

connected_routes=$(ip -4 route show dev eth0 proto kernel scope link)
if ! printf '%s\n' "$connected_routes" | awk -v cidr="$lan_cidr" '$1 == cidr { found = 1 } END { exit !found }'; then
    fail "eth0 has no connected route for $lan_cidr"
fi

default_routes=$(ip -4 route show default dev eth0)
if ! printf '%s\n' "$default_routes" | awk -v gw="$gateway" '$1 == "default" && $2 == "via" && $3 == gw { found = 1 } END { exit !found }'; then
    fail "eth0 has no default route via $gateway"
fi

lan_set=$(nft list set inet k8s_gitops_lan management_lan)
if ! printf '%s\n' "$lan_set" | grep -Fwq -- "$lan_cidr"; then
    fail "The guest firewall does not yet allow $lan_cidr"
fi

printf 'eth0 and the guest firewall are ready on %s via %s\n' "$lan_cidr" "$gateway"
