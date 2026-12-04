#!/usr/bin/env bash
# Load Fixtureland into a TripleTrail dataset over the Graph Store Protocol.
#   TT=http://localhost:7879/tt/prod tests/acceptance/load-fixtureland.sh
# TT_TOKEN, when set, is sent as a bearer token (an admin or write token).
set -euo pipefail
TT="${TT:-http://localhost:7879/tt/prod}"
here="$(cd "$(dirname "$0")" && pwd)"
fx="$here/../fixtures/fixtureland"
auth=()
[ -n "${TT_TOKEN:-}" ] && auth=(-H "Authorization: Bearer $TT_TOKEN")
put() {
  echo "loading $(basename "$1") into <$2>"
  curl -fsS -X PUT "${auth[@]}" "$TT/data?graph=$(python3 -c 'import sys,urllib.parse;print(urllib.parse.quote(sys.argv[1],safe=""))' "$2")" \
    -H 'Content-Type: text/turtle' --data-binary "@$1" -o /dev/null
}
put "$fx/network.ttl" http://example.org/fixtureland/graph
put "$fx/vehicles.ttl" http://example.org/fixtureland/vehicles
put "$fx/facilities.ttl" http://example.org/fixtureland/facilities
echo "Fixtureland loaded into $TT"
