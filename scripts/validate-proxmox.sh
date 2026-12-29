#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

for tool in flux kubectl helm yq kubeconform curl shasum; do
  command -v "$tool" >/dev/null || { echo "Required CLI missing: $tool" >&2; exit 1; }
done

work=$(mktemp -d)
trap 'rm -r "$work"' EXIT

case "$(uname -m)" in
  x86_64) arch=amd64 ;;
  arm64|aarch64) arch=arm64 ;;
  *) echo "Unsupported talosctl architecture" >&2; exit 1 ;;
esac
client=talosctl-$(uname -s | tr '[:upper:]' '[:lower:]')-$arch
sha=$(awk -v file="$client" '$2 == file {print $1}' infrastructure/talos/cli.sha256)
test -n "$sha"
if ! command -v talosctl >/dev/null || ! printf '%s  %s\n' "$sha" "$(command -v talosctl)" | shasum -a 256 -c - >/dev/null 2>&1; then
  curl -fsSL --retry 2 "https://github.com/siderolabs/talos/releases/download/v1.14.9/$client" -o "$work/talosctl"
  printf '%s  %s\n' "$sha" "$work/talosctl" | shasum -a 256 -c -
  chmod 0700 "$work/talosctl"
  export PATH="$work:$PATH"
fi
python3 infrastructure/talos/render.py "$work/config"
python3 scripts/verify-talos.py "$work/config"
read -r checksum _ url < <(awk '$2=="cilium.tgz"' infrastructure/proxmox/rebuild/artifacts.tsv)
curl -fsSL --retry 2 "$url" -o "$work/cilium.tgz"
printf '%s  %s\n' "$checksum" "$work/cilium.tgz" | shasum -a 256 -c -
helm template cilium "$work/cilium.tgz" -n kube-system --kube-version 1.35.12 \
  -f infrastructure/talos/cilium.yaml > "$work/cilium.yaml"
grep -q 'kube-proxy-replacement: "true"' "$work/cilium.yaml"
grep -q 'enable-l2-announcements: "true"' "$work/cilium.yaml"
if grep -q 'SYS_MODULE' "$work/cilium.yaml"; then exit 1; fi
for crd in v2/ciliumloadbalancerippools v2alpha1/ciliuml2announcementpolicies; do
    curl -fsSL --retry 2 "https://raw.githubusercontent.com/cilium/cilium/v1.20.6/pkg/k8s/apis/cilium.io/client/crds/$crd.yaml" \
      -o "$work/${crd#*/}.yaml"
done

kubectl kustomize proxmox/cluster > "$work/legacy-root"
kubectl kustomize kubernetes/flux/kustomizations | cmp - "$work/legacy-root"
kubectl kustomize kubernetes/flux/bootstrap > "$work/sync.yaml"
flux build kustomization proxmox-lab \
  --namespace flux-system --dry-run --recursive \
  --path kubernetes/flux/kustomizations --kustomization-file kubernetes/flux/bootstrap/cluster.yaml \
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
    yq -e '.config.connectors[] | select(.id == "kanidm") | .config.pkceChallenge == "S256"' "$work/dex-connector.yaml" >/dev/null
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

render_release traefik proxmox-lab kubernetes/system/traefik/traefik.yaml
render_release longhorn longhorn-system kubernetes/system/longhorn/longhorn.yaml

for release in kubernetes/{system,platform,monitoring}/*/*.yaml; do
  case "$release" in
    */traefik/*|*/longhorn/*|*/kube-prometheus-stack/*) continue ;;
  esac
  if ! grep -q '^kind: HelmRelease$' "$release"; then continue; fi
  name=$(yq -e 'select(.kind == "HelmRelease") | .metadata.name' "$release")
  ns=$(yq -e 'select(.kind == "HelmRelease") | .metadata.namespace' "$release")
  render_release "$name" "$ns" "$release"
done

python3 scripts/check-schemas.py "$work"

yq -e 'select(.kind == "HelmRelease") | .spec.values' kubernetes/monitoring/kube-prometheus-stack/monitoring.yaml > "$work/monitoring-values.yaml"
helm template monitoring kube-prometheus-stack --namespace cloudlab-lab --kube-version 1.35.12 \
  --repo "$(yq -e '.spec.url' kubernetes/monitoring/kube-prometheus-stack/source.yaml)" \
  --version "$(yq -e '.spec.chart.spec.version' kubernetes/monitoring/kube-prometheus-stack/monitoring.yaml)" \
  -f "$work/monitoring-values.yaml" > "$work/monitoring.yaml"
monitors=$(yq -r 'select(.kind == "ServiceMonitor") | .metadata.name' "$work/monitoring.yaml")
grep -q 'apiserver' <<< "$monitors"
if grep -Eq 'kube-(controller-manager|scheduler)$' <<< "$monitors"; then
  echo "Unexpected loopback-only Talos scrape target" >&2
  exit 1
fi
grep -q 'name: grafana-oidc' "$work/monitoring.yaml"
grep -q 'url: http://loki:3100' "$work/monitoring.yaml"
test "$(yq -e 'select(.kind == "DaemonSet" and .metadata.labels."app.kubernetes.io/name" == "prometheus-node-exporter") | .metadata.namespace' "$work/monitoring.yaml")" = node-agents

kubeconform -strict -summary -kubernetes-version 1.35.0 \
  -skip CustomResourceDefinition,Gateway,GatewayClass,HTTPRoute,GitRepository,HelmRepository,HelmRelease,Kustomization,Certificate,ClusterIssuer,SecretStore,ExternalSecret,CiliumLoadBalancerIPPool,CiliumL2AnnouncementPolicy,Issuer \
  "$work/sync.yaml" "$work/cluster.yaml" "$work/traefik.yaml" "$work/longhorn.yaml" \
  "$work"/{cert-manager,external-dns,external-secrets,dex,dex-enrolled,alloy,loki,metrics-server,kubelet-csr-approver,cilium,descheduler}.yaml

test "$(yq -e 'select(.kind == "Service" and .spec.type == "NodePort") | .spec.ports[] | .nodePort' "$work/traefik.yaml")" = 30080
test "$(yq -e 'select(.kind == "Gateway") | .metadata.name' "$work/traefik.yaml")" = lab
test "$(yq -e 'select(.kind == "HTTPRoute" and .metadata.name == "smoke") | .spec.parentRefs[0].name' "$work/cluster.yaml")" = lab
yq -e 'select(.kind == "Gateway") | .spec.listeners[] | select(.name == "web") | .allowedRoutes.namespaces.selector.matchExpressions[].values | contains(["proxmox-lab", "cloudlab-lab"])' "$work/traefik.yaml" > /dev/null
test "$(yq -Ne 'select(.kind == "PersistentVolumeClaim") | .spec.storageClassName' "$work/cluster.yaml" | sort -u)" = longhorn

test "$(yq -e 'select(.kind == "PersistentVolumeClaim" and .metadata.name == "smoke-longhorn") | .spec.storageClassName' "$work/cluster.yaml")" = longhorn
test "$(yq -e 'select(.kind == "Deployment" and .metadata.name == "smoke") | .spec.template.spec.volumes[] | select(.name == "data") | .persistentVolumeClaim.claimName' "$work/cluster.yaml")" = smoke-longhorn
test "$(yq -e 'select(.kind == "Deployment" and .metadata.name == "smoke") | .spec.template.spec.containers[] | select(.name == "http") | .volumeMounts[] | select(.name == "data") | .mountPath' "$work/cluster.yaml")" = /data
storageclass=$(yq -e 'select(.kind == "ConfigMap" and .metadata.name == "longhorn-storageclass") | .data["storageclass.yaml"]' "$work/longhorn.yaml")
test "$(yq -e '.parameters.numberOfReplicas' <<< "$storageclass")" = 1
settings=$(yq -e 'select(.kind == "ConfigMap" and .metadata.name == "longhorn-default-setting") | .data["default-setting.yaml"]' "$work/longhorn.yaml")
test "$(yq -e '.default-replica-count' <<< "$settings")" = 1
test "$(yq -e '.default-data-path' <<< "$settings")" = /var/mnt/longhorn
