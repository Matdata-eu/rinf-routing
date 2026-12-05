#!/usr/bin/env bash
# Runs on the staging server after wait-for-sync.sh: waits until the planner's routing network of
# each given environment is built by the deployed code from the data TripleTrail holds now
# (GET /readyz?fresh=true, network "up_to_date"). A deploy that bumps SCHEMA_VERSION, or a sync
# that changed the data, makes the planner rebuild net-{env} (a PROD build takes 10-15 min);
# scenarios run before that would see the old network on a busy TripleTrail (#299).
# Exits 1 after TIMEOUT_MINUTES. Usage: wait-for-network.sh [timeout min, 60] [datasets, "prod"]
set -euo pipefail
TIMEOUT=${1:-60}; ENVS=${2:-prod}
cd /opt/rinf-routing
compose=(docker compose -f docker-compose.yml -f deploy/staging/docker-compose.staging.yml)
start=$(date +%s); last=""
while :; do
  now=$("${compose[@]}" exec -T planner python - "$ENVS" <<'PY' 2>/dev/null || echo "planner not answering"
import json, sys, urllib.error, urllib.request
try:
    body = urllib.request.urlopen("http://localhost:8000/readyz?fresh=true", timeout=120).read()
except urllib.error.HTTPError as e:
    body = e.read()
nets = {n["env"]: n for n in json.loads(body)["networks"]}
print(" ".join(f"{env}={'up_to_date' if nets.get(env, {}).get('up_to_date') else 'built_from_' + str(nets.get(env, {}).get('data_version')) + '_schema_' + str(nets.get(env, {}).get('schema_version'))}" for env in sys.argv[1].split()))
PY
)
  [ "$now" != "$last" ] && { echo "$(date -u +%H:%M) networks: $now"; last=$now; }
  # Every 5 minutes, what the build is doing: its last log lines, memory, and any OOM kill
  if [ $(( ($(date +%s) - start) % 300 )) -lt 30 ] && [ $(( $(date +%s) - start )) -ge 60 ]; then
    echo "--- $(date -u +%H:%M) planner log, memory and OOM kills"
    "${compose[@]}" logs --no-color --since 5m planner 2>&1 | grep -E "network|Traceback|Error|Killed|rebuild" | tail -8 || true
    docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.CPUPerc}}' || true
    dmesg 2>/dev/null | grep -i -E "oom-kill|killed process" | tail -3 || true
  fi
  if [[ "$now" != *"planner not answering"* ]] && ! grep -qv '=up_to_date$' <<< "$(tr ' ' '\n' <<< "$now")"; then
    echo "networks up to date: $now"; exit 0
  fi
  [ $(( $(date +%s) - start )) -ge $(( TIMEOUT * 60 )) ] && { echo "networks not up to date after $TIMEOUT min: $now" >&2; exit 1; }
  sleep 30
done
