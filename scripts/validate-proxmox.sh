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

render_release() {
  local name=$1
  local namespace=$2
  local release=$3
  local chart_version chart_repo
  chart_version=$(yq -e 'select(.kind == "HelmRelease") | .spec.chart.spec.version' "$release")
  chart_repo=$(yq -e 'select(.kind == "HelmRepository") | .spec.url' "$release")
  yq -e 'select(.kind == "HelmRelease") | .spec.values' "$release" > "$work/$name-values.yaml"
  if [ "$name" = dex ]; then
    yq -r 'select(.kind == "ConfigMap") | .data["values.yaml"]' "$release" > "$work/dex-connector.yaml"
    helm template dex dex --namespace "$namespace" --repo "$chart_repo" --version "$chart_version" \
      -f "$work/dex-connector.yaml" -f "$work/dex-values.yaml" > "$work/dex-enrolled.yaml"
    printf '%s\n' 'config: {enablePasswordDB: true, connectors: []}' > "$work/dex-bootstrap.yaml"
    helm template dex dex --namespace "$namespace" --repo "$chart_repo" --version "$chart_version" \
      -f "$work/dex-connector.yaml" -f "$work/dex-bootstrap.yaml" -f "$work/dex-values.yaml" > "$work/dex.yaml"
    return
  fi
  helm template "$name" "$name" --repo "$chart_repo" --version "$chart_version" \
    --namespace "$namespace" --kube-version 1.35.12 \
    -f "$work/$name-values.yaml" > "$work/$name.yaml"
}

render_release traefik proxmox-lab proxmox/components/platform/traefik.yaml
render_release longhorn longhorn-system proxmox/components/storage/longhorn.yaml

for release in proxmox/components/{controllers,observability,identity}/*.yaml; do
  if ! grep -q '^kind: HelmRelease$' "$release"; then continue; fi
  name=$(yq -e 'select(.kind == "HelmRelease") | .metadata.name' "$release")
  ns=$(yq -e 'select(.kind == "HelmRelease") | .metadata.namespace' "$release")
  render_release "$name" "$ns" "$release"
done

python3 scripts/check-schemas.py "$work"

yq -e 'select(.kind == "HelmRelease") | .spec.values' proxmox/components/cloudlab-monitoring/monitoring.yaml > "$work/monitoring-values.yaml"
helm template monitoring kube-prometheus-stack --namespace cloudlab-lab --kube-version 1.35.12 \
  --repo "$(yq -e '.spec.url' proxmox/components/cloudlab-monitoring/source.yaml)" \
  --version "$(yq -e '.spec.chart.spec.version' proxmox/components/cloudlab-monitoring/monitoring.yaml)" \
  -f "$work/monitoring-values.yaml" > "$work/monitoring.yaml"
grep -q 'name: grafana-oidc' "$work/monitoring.yaml"
grep -q 'url: http://loki:3100' "$work/monitoring.yaml"

kubeconform -strict -summary -kubernetes-version 1.35.0 \
  -skip CustomResourceDefinition,Gateway,GatewayClass,HTTPRoute,GitRepository,HelmRepository,HelmRelease,Kustomization,Certificate,ClusterIssuer,SecretStore,ExternalSecret \
  "$work/sync.yaml" "$work/cluster.yaml" "$work/traefik.yaml" "$work/longhorn.yaml" \
  "$work"/{cert-manager,external-dns,external-secrets,dex,dex-enrolled,alloy,loki,kured,descheduler}.yaml \
  proxmox/migrations/smoke-to-longhorn.yaml

test "$(yq -e 'select(.kind == "Service" and .spec.type == "NodePort") | .spec.ports[] | .nodePort' "$work/traefik.yaml")" = 30080
test "$(yq -e 'select(.kind == "Gateway") | .metadata.name' "$work/traefik.yaml")" = lab
test "$(yq -e 'select(.kind == "HTTPRoute" and .metadata.name == "smoke") | .spec.parentRefs[0].name' "$work/cluster.yaml")" = lab
yq -e 'select(.kind == "Gateway") | .spec.listeners[] | select(.name == "web") | .allowedRoutes.namespaces.selector.matchExpressions[].values | contains(["proxmox-lab", "cloudlab-lab"])' "$work/traefik.yaml" > /dev/null
test "$(yq -e 'select(.kind == "PersistentVolumeClaim" and .metadata.name == "smoke") | .spec.storageClassName' "$work/cluster.yaml")" = local-path

test "$(yq -e 'select(.kind == "PersistentVolumeClaim" and .metadata.name == "smoke-longhorn") | .spec.storageClassName' "$work/cluster.yaml")" = longhorn
test "$(yq -e 'select(.kind == "Deployment" and .metadata.name == "smoke") | .spec.template.spec.volumes[] | select(.name == "data") | .persistentVolumeClaim.claimName' "$work/cluster.yaml")" = smoke-longhorn
storageclass=$(yq -e 'select(.kind == "ConfigMap" and .metadata.name == "longhorn-storageclass") | .data["storageclass.yaml"]' "$work/longhorn.yaml")
test "$(yq -e '.parameters.numberOfReplicas' <<< "$storageclass")" = 1
settings=$(yq -e 'select(.kind == "ConfigMap" and .metadata.name == "longhorn-default-setting") | .data["default-setting.yaml"]' "$work/longhorn.yaml")
test "$(yq -e '.default-replica-count' <<< "$settings")" = 1
test "$(yq -e '.default-data-path' <<< "$settings")" = /data/longhorn
