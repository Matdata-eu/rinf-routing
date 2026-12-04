#!/usr/bin/env bash
# Run the network spikes end to end (issues #15 and #16). Needs a tripletrail 0.3.4 binary
# (or the image) and access to ERA's SPARQL endpoint. See README.md.
#
#   TT_BIN=tripletrail ENV=prod ./spikes/network/run.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
ENV="${ENV:-prod}"
DATA="${DATA:-$here/../../data/spike/$ENV}"
STORE="${STORE:-$here/../../data/spike/store}"
OUT="${OUT:-$here/out/$ENV}"
TT_BIN="${TT_BIN:-tripletrail}"
TOKEN="${TOKEN:-spike}"
PORT="${PORT:-7878}"

python3 "$here/era_export.py" --env "$ENV" --out "$DATA"

mkdir -p "$OUT"
if [ ! -d "$STORE/$ENV" ]; then
  start=$(date +%s)
  for f in "$DATA"/*.nt; do
    g="http://data.europa.eu/949/graph/$(basename "$f" .nt)"
    "$TT_BIN" load --location "$STORE" --dataset "$ENV" --graph "$g" "$f"
  done
  echo "load: $(( $(date +%s) - start )) s" | tee "$OUT.load.txt"
fi

TRIPLETRAIL_UPDATE_TOKEN="$TOKEN" TRIPLETRAIL_ADMIN_TOKEN="$TOKEN" \
  "$TT_BIN" serve --bind "127.0.0.1:$PORT" --location "$STORE" --dataset "$ENV" \
  --union-default-graph "$ENV" --timeout 600 &
pid=$!
trap 'kill $pid' EXIT
until curl -sf "http://127.0.0.1:$PORT/\$/ready" >/dev/null; do sleep 2; done

mkdir -p "$OUT"
args=(--tt "http://127.0.0.1:$PORT" --dataset "$ENV" --token "$TOKEN")
python3 "$here/links.py" "${args[@]}" --out "$OUT/links.json" --write
python3 "$here/connectivity.py" "${args[@]}" --out "$OUT/connectivity.json"
python3 "$here/track_behind_edge.py" "${args[@]}" --out "$OUT/track-behind-edge-0076.json" \
  --fixture "$OUT/norway-tracks.ttl"
python3 "$here/track_behind_edge.py" "${args[@]}" --graph http://data.europa.eu/949/graph/1224 \
  --out "$OUT/track-behind-edge-1224.json"
