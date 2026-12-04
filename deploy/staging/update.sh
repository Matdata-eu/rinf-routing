#!/usr/bin/env bash
# Pull main and redeploy when it moved (or with --force). Pull-based, so GitHub holds no
# credentials to the server. Logs go to the journal (journalctl -u rinf-routing-update).
set -euo pipefail
DIR="${1:-/opt/rinf-routing}"
cd "$DIR"
before=$(git rev-parse HEAD)
git fetch -q origin main
git reset -q --hard origin/main
after=$(git rev-parse HEAD)
if [ "$before" = "$after" ] && [ "${2:-}" != "--force" ]; then
  exit 0
fi
echo "Deploying $after"
compose=(docker compose -f docker-compose.yml -f deploy/staging/docker-compose.staging.yml)
"${compose[@]}" pull --ignore-buildable tripletrail worker caddy
"${compose[@]}" up -d --build --remove-orphans
docker image prune -f >/dev/null
