#!/bin/sh
set -eu

routes=$(ip -4 route show dev eth0 proto kernel scope link)
networks=$(printf '%s\n' "$routes" | awk 'NF {print $1}' | paste -sd, -)
{
    printf 'flush set inet k8s_gitops_lan management_lan\n'
    if [ -n "$networks" ]; then
        printf 'add element inet k8s_gitops_lan management_lan { %s }\n' "$networks"
    fi
} | nft -f -
