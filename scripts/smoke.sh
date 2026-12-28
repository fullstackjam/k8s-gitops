#!/usr/bin/env bash
set -euo pipefail
: "${KUBECONFIG:?Select the Proxmox kubeconfig explicitly}"
while read -r _ name _; do
    kubectl wait --for=condition=Ready node/"$name" --timeout=45s
done < proxmox/pve/vm-autostart.tsv
for name in $(yq '.metadata.name' proxmox/cluster/reconciliation.yaml | grep '^proxmox-'); do
    if [[ "$name" = proxmox-cloudlab-public && "${ACTIVATE:-0}" != 1 ]]; then continue; fi
    kubectl -n flux-system wait --for=condition=Ready kustomization/"$name" --timeout=60s
done
kubectl -n cloudlab-lab wait --for=condition=Ready certificate/kanidm-tls --timeout=30s
kubectl -n proxmox-lab wait --for=condition=Ready certificate/lab-tls --timeout=30s
kubectl -n kube-system rollout status daemonset/cilium --timeout=60s
kubectl -n kube-system rollout status deployment/hubble-relay --timeout=60s
kubectl -n proxmox-lab get service lab-tls -o json | jq -e '.status.loadBalancer.ingress[0].ip == "192.168.2.200"'
kubectl -n cloudlab-lab get pvc
kubectl get helmreleases -A
for endpoint in draw speedtest ntfy; do
    curl -fsS --max-time 10 "https://$endpoint.lab.fullstackjam.com/" >/dev/null
done
curl -fsS --max-time 10 https://auth.lab.fullstackjam.com:30444/status >/dev/null
curl -fsS --max-time 10 https://dex.lab.fullstackjam.com/.well-known/openid-configuration |
    jq -e '.issuer == "https://dex.lab.fullstackjam.com"' >/dev/null
kubectl -n cloudlab-lab rollout status statefulset/loki --timeout=45s
kubectl -n node-agents rollout status daemonset/alloy --timeout=45s
