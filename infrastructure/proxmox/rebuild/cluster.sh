# Sourced by up.sh after all three Talos servers are Ready.
kubernetes=$root/kubernetes
kube apply --server-side --field-manager=cloudlab-rebuild -f - < "$state/artifacts/install.yaml"
for crd in helmrepositories.source.toolkit.fluxcd.io helmreleases.helm.toolkit.fluxcd.io \
    gitrepositories.source.toolkit.fluxcd.io kustomizations.kustomize.toolkit.fluxcd.io; do
    kube wait --for=condition=Established "crd/$crd" --timeout=120s
done
for controller in source-controller kustomize-controller helm-controller; do
    kube -n flux-system rollout status "deployment/$controller" --timeout=300s
done

# Serve authenticated kubelet TLS before using exec during the data restore.
kube apply -f - < "$kubernetes/system/kubelet-csr-approver/kubelet-csr-approver.yaml"
kube -n kube-system wait --for=condition=Ready helmrelease/kubelet-csr-approver --timeout=600s
while read -r _ name _ <&3; do
    poll 36 kube get --raw "/api/v1/nodes/$name/proxy/healthz"
done 3< "$inventory"
kube apply -f - < "$kubernetes/apps/namespace/namespace.yaml"
apply_secrets() {
    python3 "$rebuild/recovery.py" secrets "$seed" "$@" |
        kube apply --server-side --field-manager=cloudlab-rebuild -f - >/dev/null 2>&1 ||
        die "Failed to provision the recovery Secrets."
}
apply_secrets
kube apply -f - < "$kubernetes/system/namespaces/namespaces.yaml"
# Preserve an enrolled client on subsequent runs, including activation.
clients=$(kube -n identity-inputs get secret clients --ignore-not-found -o json)
if [ -n "$clients" ]; then
    jq --slurpfile prior <(printf '%s' "$clients") '
        (.items[] | select(.metadata.namespace == "identity-inputs" and .metadata.name == "clients").data)
        |= (. + ($prior[0].data | {kanidm, enrollment}))' "$seed/platform.json"
else
    # An old vault reference cannot enroll a client in a new identity database.
    jq '(.items[] | select(.metadata.namespace == "identity-inputs" and .metadata.name == "clients").data)
        |= (. + {kanidm: ("unenrolled" | @base64),
                  enrollment: ({config: {enablePasswordDB: true, connectors: []}} | tojson | @base64)})' \
        "$seed/platform.json"
fi | kube apply --server-side --field-manager=cloudlab-rebuild -f - >/dev/null 2>&1 ||
    die "Failed to install platform credentials."
unset clients
restored=$(kube -n cloudlab-lab get configmap cos-recovery --ignore-not-found -o 'jsonpath={.data.snapshot}')
if [ -n "$restored" ]; then
    [ "$restored" = "$backup_id" ] || die "The cluster already restored a different COS snapshot."
else
    tunnel_secret=$(kube -n infra get secret cloudflared --ignore-not-found -o name)
    [ -z "$tunnel_secret" ] ||
        die "The Tunnel is already configured. Refusing to restore application data over it."
    [ -z "$(kube -n flux-system get kustomization proxmox-lab --ignore-not-found -o name)" ] ||
        die "The cluster already has an active Flux root. Use the live recovery runbook."
    echo "CHANGED: restoring COS snapshot"
    kube apply -f - < "$kubernetes/system/longhorn/longhorn.yaml"
    kube -n longhorn-system wait --for=condition=Ready helmrelease/longhorn --timeout=900s
    # Only a newly created empty claim may authorize first-time administrator recovery.
    if [ -z "$(kube -n cloudlab-lab get pvc kanidm --ignore-not-found -o name)" ]; then
        uid=$(awk 'BEGIN {RS="\n---\n"; ORS="\n"} /^apiVersion: v1\nkind: PersistentVolumeClaim\n/ {print}' \
            "$kubernetes/platform/kanidm/kanidm.yaml" | kube create -f - -o jsonpath='{.metadata.uid}')
        [ -n "$uid" ] || die "Missing Kanidm claim identity."
        kube -n cloudlab-lab create configmap kanidm-first-boot --from-literal="uid=$uid"
    fi
    kube apply -f - < "$kubernetes/apps/mongodb/mongodb.yaml"
    kube -n cloudlab-lab rollout status statefulset/health-auto-export-mongo --timeout=420s
    # The password is expanded inside the MongoDB container.
    # shellcheck disable=SC2016
    kube -n cloudlab-lab exec -i health-auto-export-mongo-0 -c mongo -- bash -ec '
        mongorestore --host 127.0.0.1 --username health-auto-export --authenticationDatabase admin \
          --config=<(printf "password: %s\n" "$MONGO_APP_PASSWORD") \
          --archive --gzip --drop --stopOnError --quiet --nsInclude="health-auto-export.*"
    ' < "$state/restore/health-auto-export.archive.gz"
    kube -n cloudlab-lab exec health-auto-export-mongo-0 -c mongo -- mongosh --quiet --eval '
        if (!db.getSiblingDB("admin").auth("health-auto-export", process.env.MONGO_APP_PASSWORD)) quit(1);
        const collections = db.getSiblingDB("health-auto-export").getCollectionNames();
        if (!collections.length) quit(1);
        print("Verified MongoDB restore: " + collections.length + " collections");
    '

    awk 'BEGIN {RS="\n---\n"; ORS="\n"} /^apiVersion: v1\nkind: PersistentVolumeClaim\n/ {print}' \
        "$kubernetes/apps/uptime-kuma/uptime-kuma.yaml" | kube apply -f -
    kube apply -f - <<'YAML'
apiVersion: v1
kind: Pod
metadata:
  name: rebuild-kuma-volume
  namespace: cloudlab-lab
spec:
  restartPolicy: Never
  automountServiceAccountToken: false
  containers:
    - name: restore
      image: node:22-bookworm-slim@sha256:47725aca53d3295ec2d3be8f62726599b3033cc262edc2c7e429909b3ac599fc
      command: ["sleep", "3600"]
      volumeMounts:
        - name: data
          mountPath: /data
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: uptime-kuma
YAML
    kube -n cloudlab-lab wait --for=condition=Ready pod/rebuild-kuma-volume --timeout=420s
    kube -n cloudlab-lab exec -i rebuild-kuma-volume -- sh -ec '
        umask 077
        cat > /data/kuma.db.incoming
        node --no-warnings -e '\''
          const db=new (require("node:sqlite").DatabaseSync)("/data/kuma.db.incoming",{readOnly:true});
          if(db.prepare("PRAGMA quick_check").get().quick_check!=="ok") process.exit(1);
        '\''
        mv /data/kuma.db.incoming /data/kuma.db
    ' < "$state/restore/kuma.db"
    kube -n cloudlab-lab delete pod rebuild-kuma-volume --wait --timeout=180s
    kube -n cloudlab-lab create configmap cos-recovery --from-literal="snapshot=$backup_id"
fi

# The source stays pinned to the revision checked out for this run until LAN acceptance.
jq -n --arg branch "$branch" --arg revision "$revision" --arg url "$repository" '{
    apiVersion:"source.toolkit.fluxcd.io/v1",kind:"GitRepository",
    metadata:{name:"proxmox-lab",namespace:"flux-system"},
    spec:{interval:"1m0s",url:$url,ref:{branch:$branch,commit:$revision}}
}' | kube apply --server-side --field-manager=cloudlab-rebuild -f -
kube apply -f - < "$root/kubernetes/flux/bootstrap/cluster.yaml"
for component in proxmox-lab proxmox-smoke proxmox-cloudlab-data proxmox-controllers proxmox-bindings \
    proxmox-observability proxmox-utilities proxmox-identity proxmox-cloudlab-monitoring; do
    kube -n flux-system wait --for=create "kustomization/$component" --timeout=300s
    # Allow a cold image pull plus one Flux reconciliation interval.
    timeout=25m
    if [[ "$component" == proxmox-cloudlab-data ]]; then timeout=55m; fi
    if ! kube -n flux-system wait --for=condition=Ready "kustomization/$component" --timeout="$timeout"; then
        kube -n flux-system get "kustomization/$component" >&2 || true
        kube get pods -A --field-selector=status.phase=Pending -o wide >&2 || true
        die "Flux component $component did not become ready within $timeout."
    fi
done
curl -fsS --retry 3 --max-time 10 "http://$(guest_ip 100):30080/id"
kube -n cloudlab-lab exec deploy/health-auto-export -c server -- node -e '
fetch("http://127.0.0.1:3001/api/metrics/step_count", {
  headers:{"api-key":process.env.READ_TOKEN}, signal:AbortSignal.timeout(7000)
}).then(res=>{
  if(!res.ok) throw Error("Health read returned HTTP " + res.status);
  return res.body.cancel();
}).catch(error=>{ console.error(error.message); process.exitCode=1; });'
printf '\nLAN storage and Flux workload checks passed.\n'

if [ "$activate" -eq 1 ]; then
    # Flag confirms that the previous connector and writers are stopped.
    kube -n flux-system wait --for=create kustomization/proxmox-cloudlab-public --timeout=300s
    kube create namespace infra --dry-run=client -o yaml | kube apply -f -
    apply_secrets --tunnel
    kube -n flux-system wait --for=condition=Ready kustomization/proxmox-cloudlab-public --timeout=600s
    candidate=$(kube -n cloudlab-lab get pods -l app=whoami -o jsonpath='{.items[0].metadata.name}')
    verify_origin() {
        curl -fsS --max-time 10 https://whoami.fullstackjam.com/ | grep -Fx "Hostname: $candidate"
    }
    poll 12 verify_origin
    install -d -m 0700 /etc/cloudlab /opt/cloudlab-backup
    install -m 0600 "$seed/backup.env" /etc/cloudlab/backup.env
    install -m 0700 "$root/infrastructure/proxmox/backup/backup.sh" /opt/cloudlab-backup/
    install -m 0600 "$root/infrastructure/proxmox/backup/export-kuma.py" /opt/cloudlab-backup/
    install -m 0644 "$root/infrastructure/proxmox/backup/"cloudlab-backup.{service,timer} /etc/systemd/system/
    systemctl daemon-reload
    systemctl enable --now cloudlab-backup.timer
    printf 'Public Proxmox origin verified and the COS backup timer enabled.\n'
fi

kube -n flux-system patch gitrepository proxmox-lab --type=merge -p '{"spec":{"ref":{"commit":null}}}'
