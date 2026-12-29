#!/usr/bin/env bash
set -euo pipefail
umask 077
: "${RESTIC_REPOSITORY:?}" "${RESTIC_PASSWORD:?}" "${AWS_ACCESS_KEY_ID:?}" "${AWS_SECRET_ACCESS_KEY:?}"
state=/var/lib/cloudlab-talos
export AWS_DEFAULT_REGION=na-ashburn RESTIC_CACHE_DIR=$state/backup-cache
kube=("$state/artifacts/kubectl" --kubeconfig "$state/kubeconfig" -n cloudlab-lab)
exec 9>"$state/backup.lock"
flock -n 9 || exit 1
stage=$(mktemp -d "$state/cloudlab-backup.XXXXXX")
trap 'rm -rf "$stage"' EXIT
raw=$(mktemp "$state/cloudlab-kuma.XXXXXX")
trap 'rm -rf "$stage"; rm -f "$raw"' EXIT
"${kube[@]}" rollout status deployment/uptime-kuma --timeout=300s
"${kube[@]}" rollout status statefulset/health-auto-export-mongo --timeout=300s

"${kube[@]}" exec deployment/uptime-kuma -- node --no-warnings -e '
const { backup, DatabaseSync } = require("node:sqlite");
const fs = require("node:fs");
const dir = fs.mkdtempSync("/tmp/kuma-backup.");
const path = dir + "/snapshot.db";
(async () => {
  const source = new DatabaseSync("/app/data/kuma.db", { readOnly: true });
  try {
    await backup(source, path);
    process.stdout.write(fs.readFileSync(path));
  } finally {
    source.close();
    fs.rmSync(dir, { recursive: true, force: true });
  }
})().catch(() => process.exitCode = 1);
' > "$raw"
python3 "$(dirname "$0")/export-kuma.py" "$raw" "$stage/kuma.db"
"${kube[@]}" exec -i health-auto-export-mongo-0 -c mongo -- bash -es > "$stage/health-auto-export.archive.gz" <<'MONGO'
  mongodump --host 127.0.0.1 --username health-auto-export --authenticationDatabase admin \
    --config=<(printf "password: %s\n" "$MONGO_APP_PASSWORD") \
    --db health-auto-export --archive --gzip
MONGO
gzip -t "$stage/health-auto-export.archive.gz"
restic -o s3.bucket-lookup=dns backup "$stage" --host cloudlab --tag cloudlab
restic -o s3.bucket-lookup=dns forget --tag cloudlab --host cloudlab --group-by host,tags --keep-within 30d --prune
restic -o s3.bucket-lookup=dns check --read-data-subset=5%
