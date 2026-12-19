#!/usr/bin/env bash
# Push this folder to your Contabo server and (re)start the bot there.
#
#   ./deploy.sh root@YOUR_SERVER_IP            # Docker (recommended)
#   ./deploy.sh root@YOUR_SERVER_IP systemd    # venv + systemd, no Docker
#
# The server needs the folder on first run: python3, rsync, and either docker
# (+ compose plugin) or python3-venv. The .env stays on the server only.
set -euo pipefail

HOST="${1:?usage: ./deploy.sh user@host [systemd]}"
MODE="${2:-docker}"
REMOTE_DIR="/opt/tradebot"

echo "==> syncing to ${HOST}:${REMOTE_DIR}"
ssh "$HOST" "mkdir -p ${REMOTE_DIR}"
rsync -az --delete \
  --exclude '.git' --exclude '.venv' --exclude '__pycache__' \
  --exclude '.env' --exclude '*.pyc' \
  ./ "${HOST}:${REMOTE_DIR}/"

if [[ ! -f .env ]]; then
  echo "!! no local .env: remember to create ${REMOTE_DIR}/.env on the server"
fi

if [[ "$MODE" == "systemd" ]]; then
  echo "==> installing systemd unit"
  scp deploy/tradebot.service "${HOST}:/etc/systemd/system/tradebot.service"
  ssh "$HOST" "set -e
    cd ${REMOTE_DIR}
    python3 -m venv .venv
    ./.venv/bin/pip install -q --upgrade pip
    ./.venv/bin/pip install -q -r requirements.txt
    chmod 600 .env || true
    systemctl daemon-reload
    systemctl enable --now tradebot
    systemctl restart tradebot
    systemctl --no-pager --lines=20 status tradebot"
else
  echo "==> building and starting container"
  ssh "$HOST" "set -e
    cd ${REMOTE_DIR}
    chmod 600 .env 2>/dev/null || echo '!! .env missing on server'
    docker compose up -d --build
    docker compose ps"
fi
