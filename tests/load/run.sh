#!/usr/bin/env bash
# Load test of the planner on PROD data (#323): locustfile.py at 1, 5, 10 and 25 users, one
# stage after the other, then summarize.py writes report.md.
#
#   tests/load/run.sh http://127.0.0.1:8090 [ssh-target]
#
# With an ssh target (root@host, key in SSH_KEY), the containers' memory and CPU are sampled every
# 5 s during each stage (docker stats). LOAD_USERS (default "1 5 10 25") and LOAD_STAGE (default
# 3m per stage) change the stages. Results go to LOAD_OUT (default load-results/).
set -euo pipefail
HOST=${1:?usage: run.sh <planner url> [ssh-target]}
TARGET=${2:-}
USERS=${LOAD_USERS:-1 5 10 25}
STAGE=${LOAD_STAGE:-3m}
OUT=${LOAD_OUT:-load-results}
HERE=$(cd "$(dirname "$0")" && pwd)
command -v locust >/dev/null || { echo "locust is not installed (pip install -r tests/load/requirements.txt)" >&2; exit 2; }
mkdir -p "$OUT"
[[ "$STAGE" =~ ^[0-9]+[smh]$ ]] || { echo "LOAD_STAGE: a number with s, m or h" >&2; exit 2; }

# Where one journey's time goes, before any load (single user, cold then warm), and what the
# server's CPU is (shared vCPUs show as steal time in vmstat's "st" column).
python3 "$HERE/profile.py" "$HOST" "$OUT" "${LOAD_PROFILE_RUNS:-5}" || echo "profile failed" >&2
if [ -n "$TARGET" ]; then
  ssh -o BatchMode=yes ${SSH_KEY:+-i "$SSH_KEY"} "$TARGET" \
    'nproc; grep -m1 "model name" /proc/cpuinfo; free -m; vmstat 1 5' > "$OUT/server.txt" 2>&1 || true
fi

for n in $USERS; do
  [[ "$n" =~ ^[0-9]+$ ]] || { echo "LOAD_USERS: numbers only" >&2; exit 2; }
  echo "== $n users for $STAGE"
  sampler=""
  if [ -n "$TARGET" ]; then
    ( while true; do
        ssh -o BatchMode=yes ${SSH_KEY:+-i "$SSH_KEY"} "$TARGET" \
          "docker stats --no-stream --format '{{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}'" 2>/dev/null \
          | sed "s/^/$(date +%s)\t/" >> "$OUT/stats-$n.tsv" || true
        sleep 5
      done ) &
    sampler=$!
  fi
  rc=0
  locust -f "$HERE/locustfile.py" --host "$HOST" --headless --only-summary \
    -u "$n" -r "$n" -t "$STAGE" --stop-timeout 30 --csv "$OUT/stage-$n" || rc=$?
  [ -n "$sampler" ] && kill "$sampler" 2>/dev/null || true
  # 1 means some requests failed, which the report counts; 3 means the places did not resolve
  if [ "$rc" -eq 3 ]; then echo "load test setup failed: the places did not resolve on $HOST" >&2; exit 3; fi
done
python3 "$HERE/summarize.py" "$OUT" $USERS > "$OUT/report.md"
[ -f "$OUT/profile.md" ] && { echo; cat "$OUT/profile.md"; } >> "$OUT/report.md"
[ -f "$OUT/server.txt" ] && { printf '\n## Server\n\n```\n'; cat "$OUT/server.txt"; printf '```\n'; } >> "$OUT/report.md"
cat "$OUT/report.md"
