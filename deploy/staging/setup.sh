#!/usr/bin/env bash
# One-time setup of the RINF Routing staging server (ADR 0010). Run as root on a fresh
# Ubuntu 24.04 server:  curl -fsSL <raw url of this file> | bash -s -- <host name>
# Idempotent: running it again keeps the existing .env and only updates the rest.
set -euo pipefail

HOST="${1:?usage: setup.sh <host name, e.g. routing-staging.example.eu>}"
DIR=/opt/rinf-routing
REPO=https://github.com/Matdata-eu/rinf-routing.git

# Docker Engine with the compose plugin.
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi

# Checkout of main.
if [ ! -d "$DIR/.git" ]; then
  git clone --branch main "$REPO" "$DIR"
fi
cd "$DIR"

# .env: generated once, never committed.
if [ ! -f .env ]; then
  token=$(openssl rand -hex 32)
  password=$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-24)
  hash=$(docker run --rm caddy:2 caddy hash-password --plaintext "$password")
  cat > .env <<ENV
RR_TRIPLETRAIL_TOKEN=$token
RR_ENVS=prod,uat
RR_ONLY_GRAPHS=
RR_STAGING_HOST=$HOST
RR_STAGING_USER=qa
RR_STAGING_PASSWORD_HASH=$hash
RR_IMAGE=local/rinf-routing
ENV
  chmod 600 .env
  echo "Basic auth: user qa, password $password"
  echo "QA secret RR_STAGING_URL: https://qa:$password@$HOST"
  echo "(shown once; store it in the repository secret RR_STAGING_URL)"
fi

# Deploy now, then every 15 minutes when main has moved (deploy/staging/update.sh).
install -m 755 deploy/staging/update.sh /usr/local/bin/rinf-routing-update
cat > /etc/systemd/system/rinf-routing-update.service <<UNIT
[Unit]
Description=Update RINF Routing staging from main
After=docker.service network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/bin/rinf-routing-update $DIR
UNIT
cat > /etc/systemd/system/rinf-routing-update.timer <<UNIT
[Unit]
Description=Update RINF Routing staging every 15 minutes
[Timer]
OnBootSec=2min
OnUnitActiveSec=15min
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now rinf-routing-update.timer
/usr/local/bin/rinf-routing-update "$DIR" --force
echo "Staging is starting on https://$HOST. The first full PROD and UAT sync takes a few hours."
