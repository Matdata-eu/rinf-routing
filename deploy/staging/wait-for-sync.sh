#!/usr/bin/env bash
# Runs on the staging server: waits until the worker has loaded PROD and UAT, i.e. the number
# of named graphs in each dataset has not changed for STABLE_MINUTES. Exits 1 after
# TIMEOUT_MINUTES. Usage: wait-for-sync.sh [timeout minutes, default 300] [stable, default 15]
set -euo pipefail
TIMEOUT=${1:-300}; STABLE=${2:-15}
cd /opt/rinf-routing
token=$(grep ^RR_TRIPLETRAIL_TOKEN= .env | cut -d= -f2)
count() {
  curl -fsS -H "Authorization: Bearer $token" --data-urlencode \
    'query=SELECT (COUNT(DISTINCT ?g) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } }' \
    -H 'Accept: text/csv' "http://127.0.0.1:${RR_TRIPLETRAIL_PORT:-7879}/$1/query" | tail -1 | tr -d '\r'
}
last=""; since=$(date +%s); start=$(date +%s)
while :; do
  now="$(count prod 2>/dev/null || echo 0)/$(count uat 2>/dev/null || echo 0)"
  [ "$now" != "$last" ] && { echo "$(date -u +%H:%M) graphs prod/uat: $now"; last=$now; since=$(date +%s); }
  if [ "${now%/*}" -gt 0 ] && [ "${now#*/}" -gt 0 ] && [ $(( $(date +%s) - since )) -ge $(( STABLE * 60 )) ]; then
    echo "sync stable"; exit 0
  fi
  [ $(( $(date +%s) - start )) -ge $(( TIMEOUT * 60 )) ] && { echo "sync not stable after $TIMEOUT min" >&2; exit 1; }
  sleep 60
done
