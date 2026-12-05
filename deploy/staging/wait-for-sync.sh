#!/usr/bin/env bash
# Runs on the staging server: waits until the worker has loaded the given datasets, i.e. each
# has at least one named graph and the counts have not changed for STABLE_MINUTES. Exits 1
# after TIMEOUT_MINUTES. The worker syncs one environment after the other, so wait only for the
# ones the scenarios need. Usage: wait-for-sync.sh [timeout min, 300] [stable min, 15] [datasets, "prod"]
set -euo pipefail
TIMEOUT=${1:-300}; STABLE=${2:-15}; read -r -a DATASETS <<< "${3:-prod}"
cd /opt/rinf-routing
token=$(grep ^RR_TRIPLETRAIL_TOKEN= .env | cut -d= -f2)
count() {
  curl -fsS -H "Authorization: Bearer $token" --data-urlencode \
    'query=SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }' \
    -H 'Accept: text/csv' "http://127.0.0.1:${RR_TRIPLETRAIL_PORT:-7879}/$1/query" | tail -1 | tr -d '\r'
}
last=""; since=$(date +%s); start=$(date +%s)
while :; do
  now=""; empty=0
  for d in "${DATASETS[@]}"; do
    n=$(count "$d" 2>/dev/null || echo 0); [ "${n:-0}" -gt 0 ] || empty=1; now="$now $d=$n"
  done
  [ "$now" != "$last" ] && { echo "$(date -u +%H:%M) graphs:$now"; last=$now; since=$(date +%s); }
  if [ $empty -eq 0 ] && [ $(( $(date +%s) - since )) -ge $(( STABLE * 60 )) ]; then
    echo "sync stable:$now"; exit 0
  fi
  [ $(( $(date +%s) - start )) -ge $(( TIMEOUT * 60 )) ] && { echo "sync not stable after $TIMEOUT min:$now" >&2; exit 1; }
  sleep 60
done
