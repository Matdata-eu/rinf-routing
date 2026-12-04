#!/usr/bin/env bash
# Runs on the freshly created staging server (as root), called by .github/workflows/staging.yml:
#   ssh root@<ip> 'bash -s' < deploy/staging/provision.sh <git sha>
# Installs Docker, checks out <sha>, and starts the stack on the attached data volume.
set -euo pipefail
SHA="${1:?usage: provision.sh <git sha>}"
DIR=/opt/rinf-routing

# The persistent volume (automounted by Hetzner at /mnt/HC_Volume_<id>).
DATA=$(ls -d /mnt/HC_Volume_* | head -1)
[ -n "$DATA" ] || { echo "no data volume mounted" >&2; exit 1; }
mkdir -p "$DATA/tripletrail" "$DATA/worker"

command -v docker >/dev/null || curl -fsSL https://get.docker.com | sh >/dev/null

rm -rf "$DIR"
git clone -q https://github.com/Matdata-eu/rinf-routing.git "$DIR"
git -C "$DIR" checkout -q "$SHA"
cd "$DIR"

# The token only lives for this server; TripleTrail is not reachable from outside anyway.
cat > .env <<ENV
RR_TRIPLETRAIL_TOKEN=$(openssl rand -hex 32)
RR_ENVS=prod,uat
RR_ONLY_GRAPHS=
RR_IMAGE=local/rinf-routing
RR_DATA_DIR=$DATA
ENV
chmod 600 .env

compose=(docker compose -f docker-compose.yml -f deploy/staging/docker-compose.staging.yml)
"${compose[@]}" pull -q tripletrail worker
"${compose[@]}" up -d --build --wait tripletrail planner web
"${compose[@]}" up -d worker
echo "stack up at $SHA, data on $DATA"
