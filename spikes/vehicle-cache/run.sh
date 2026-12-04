#!/usr/bin/env bash
# Spike #37 end to end: start TripleTrail 0.3.4 twice (with and without --union-default-graph)
# on a scratch directory and measure. Needs the tripletrail 0.3.4 binary (release asset).
#
#   TT_BIN=/path/to/tripletrail ./spikes/vehicle-cache/run.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
TT_BIN="${TT_BIN:-tripletrail}"
PORT="${PORT:-7899}"
STORE="$(mktemp -d)"
trap 'kill ${pid:-0} 2>/dev/null || true; rm -rf "$STORE"' EXIT

serve() {
  TRIPLETRAIL_UPDATE_TOKEN=spike TRIPLETRAIL_ADMIN_TOKEN=spike \
    "$TT_BIN" serve --bind "127.0.0.1:$PORT" --location "$STORE" --dataset spike "$@" >"$STORE.log" 2>&1 &
  pid=$!
  until curl -sf "http://127.0.0.1:$PORT/\$/ready" >/dev/null; do sleep 1; done
}

# 1. with --union-default-graph, as docker-compose.yml runs prod and uat
serve --union-default-graph spike
python3 "$here/spike.py" --tt "http://127.0.0.1:$PORT" --grid 5 --repeat 1 >/dev/null 2>"$STORE.union.err" \
  && echo "union: pgr:vehicle accepted" || echo "union: $(tail -1 "$STORE.union.err")"
kill $pid; wait $pid 2>/dev/null || true; rm -rf "${STORE:?}"/*

# 2. without it: the measurements
serve
python3 "$here/spike.py" --tt "http://127.0.0.1:$PORT" --grid "${GRID:-150}" --repeat "${REPEAT:-5}" \
  --out "$here/out/grid${GRID:-150}.json" >/dev/null
echo "results in $here/out/"
