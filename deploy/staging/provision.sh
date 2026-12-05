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

# Docker keeps everything (images, named volumes with TripleTrail's and the worker's data) on
# the volume, so the next run reuses both and the containers' own users own their data.
mkdir -p /etc/docker "$DATA/docker"
echo "{\"data-root\": \"$DATA/docker\"}" > /etc/docker/daemon.json
command -v docker >/dev/null || curl -fsSL https://get.docker.com | sh >/dev/null
systemctl restart docker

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
# cpx42 has 8 vCPU; TripleTrail uses less than one under load (docs/operations.md).
RR_WORKERS=4
# Every scenario and load-test request comes from the one runner through the tunnel: no rate limit.
RR_RATE_LIMIT_PER_MIN=0
ENV
chmod 600 .env

compose=(docker compose -f docker-compose.yml -f deploy/staging/docker-compose.staging.yml)
"${compose[@]}" pull -q tripletrail worker
# The build cache on the volume can outlive the server that wrote it and then refer to
# snapshots that no longer exist ("parent snapshot ... does not exist"): start clean.
docker builder prune -af >/dev/null 2>&1 || true
if ! "${compose[@]}" up -d --build --wait --wait-timeout 300 tripletrail planner web; then
  "${compose[@]}" ps
  "${compose[@]}" logs --tail 80 tripletrail planner
  exit 1
fi
"${compose[@]}" up -d worker
echo "stack up at $SHA, data on $DATA"
