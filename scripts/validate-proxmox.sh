#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

for tool in flux kubectl helm yq kubeconform; do
  command -v "$tool" >/dev/null || { echo "Required CLI missing: $tool" >&2; exit 1; }
done

work=$(mktemp -d)
trap 'rm -r "$work"' EXIT

kubectl kustomize proxmox/sync > "$work/sync.yaml"
flux build kustomization proxmox-lab \
  --namespace flux-system --dry-run --recursive \
  --path proxmox/cluster --kustomization-file proxmox/sync/cluster.yaml \
  --local-sources GitRepository/flux-system/proxmox-lab=. > "$work/cluster.yaml"

release=proxmox/components/platform/traefik.yaml
chart_version=$(yq -e 'select(.kind == "HelmRelease") | .spec.chart.spec.version' "$release")
chart_repo=$(yq -e 'select(.kind == "HelmRepository") | .spec.url' "$release")
yq -e 'select(.kind == "HelmRelease") | .spec.values' "$release" > "$work/values.yaml"
helm template traefik traefik --repo "$chart_repo" --version "$chart_version" \
  --namespace proxmox-lab --kube-version 1.35.12 \
  -f "$work/values.yaml" > "$work/traefik.yaml"

kubeconform -strict -summary -kubernetes-version 1.35.0 \
  -skip CustomResourceDefinition,Gateway,GatewayClass,HTTPRoute,GitRepository,HelmRepository,HelmRelease,Kustomization \
  "$work/sync.yaml" "$work/cluster.yaml" "$work/traefik.yaml"

test "$(yq -e 'select(.kind == "Service" and .spec.type == "NodePort") | .spec.ports[] | .nodePort' "$work/traefik.yaml")" = 30080
test "$(yq -e 'select(.kind == "Gateway") | .metadata.name' "$work/traefik.yaml")" = lab
test "$(yq -e 'select(.kind == "HTTPRoute") | .spec.parentRefs[0].name' "$work/cluster.yaml")" = lab
test "$(yq -e 'select(.kind == "PersistentVolumeClaim") | .spec.storageClassName' "$work/cluster.yaml")" = local-path
