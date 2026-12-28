#!/usr/bin/env bash
set -euo pipefail
umask 077

vmid=$1
node_ip=$2
work=$(dirname "$(realpath "$0")")
cloud-init status --wait
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq qemu-guest-agent open-iscsi nfs-common nftables restic
systemctl enable --now iscsid
systemctl start qemu-guest-agent
if systemctl cat multipathd.service >/dev/null 2>&1; then
    systemctl disable --now multipathd.socket multipathd.service
fi

udevadm settle
media=$(lsblk -dnpo PATH,SERIAL | awk -v serial="LABDATA$vmid" '$2==serial {print $1}')
test -b "$media"
test "$(lsblk -ln -o TYPE "$media")" = disk
filesystem=$(blkid -s TYPE -o value "$media" || true)
if [ -z "$filesystem" ]; then
    test -z "$(wipefs --noheadings "$media")"
    mkfs.ext4 -F -q "$media"
else
    test "$filesystem" = ext4
fi
uuid=$(blkid -s UUID -o value "$media")
install -d -m 0755 /data
if findmnt --fstab --mountpoint /data >/dev/null; then
    test "$(findmnt --fstab --mountpoint /data -n -o SOURCE)" = "UUID=$uuid"
else
    printf 'UUID=%s /data ext4 defaults 0 2\n' "$uuid" >> /etc/fstab
fi
systemctl daemon-reload
mountpoint -q /data || mount /data
test "$(findmnt --mountpoint /data -n -o UUID)" = "$uuid"
install -d -m 0755 /data/k3s/storage /data/longhorn

mgmt_if=$(ip -4 route show default | awk 'NR == 1 {for(i=1;i<NF;i++) if ($i=="dev") print $(i+1)}')
private_if=$(ip -4 route get 172.29.233.1 | awk 'NR == 1 {for(i=1;i<NF;i++) if ($i=="dev") print $(i+1)}')
test -n "$mgmt_if" && test -n "$private_if" && test "$mgmt_if" != "$private_if"
ip -4 -o addr show dev "$private_if" | awk -v ip="$node_ip/24" '$4==ip { found=1 } END {exit !found}'
sed "s/eth0/$mgmt_if/g" "$work/host/lan.nft" > /etc/k8s-gitops-lan.nft
nft -c -f /etc/k8s-gitops-lan.nft
sed "s/eth0/$mgmt_if/g" "$work/host/refresh-lan.sh" > /usr/local/sbin/k8s-gitops-refresh-lan
chmod 0755 /usr/local/sbin/k8s-gitops-refresh-lan
install -m 0644 "$work/host/"k8s-gitops-lan*.service "$work/host/k8s-gitops-lan-refresh.timer" /etc/systemd/system/
install -d -m 0755 /etc/rancher/k3s/config.yaml.d /etc/systemd/system/k3s.service.d /data/k3s/server/agent/images
install -m 0600 "$work/host/k3s.yaml" /etc/rancher/k3s/config.yaml
install -m 0644 "$work/host/"{data-mount,lan-dependency}.conf /etc/systemd/system/k3s.service.d/
install -m 0644 "$work/k3s.service" /etc/systemd/system/k3s.service
install -m 0755 "$work/k3s" /usr/local/bin/k3s
if ! cmp -s "$work/k3s-airgap-images-amd64.tar.zst" /data/k3s/server/agent/images/k3s-airgap-images-amd64.tar.zst; then
    install -m 0644 "$work/k3s-airgap-images-amd64.tar.zst" /data/k3s/server/agent/images/k3s-airgap-images-amd64.tar.zst
fi
{
    printf 'node-ip: %s\nadvertise-address: %s\nflannel-iface: %s\n' "$node_ip" "$node_ip" "$private_if"
    if [ "$vmid" = 100 ]; then
        printf 'cluster-init: true\n'
    else
        test -s /etc/rancher/k3s/join-token
        printf 'server: https://172.29.233.11:6443\ntoken-file: /etc/rancher/k3s/join-token\n'
    fi
} > /etc/rancher/k3s/config.yaml.d/10-node.yaml
systemctl daemon-reload
systemctl enable --now k8s-gitops-lan.service k8s-gitops-lan-refresh.timer
systemctl enable --now k3s
