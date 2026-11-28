#!/usr/bin/env bash
# Oscar: one-time server setup for Ubuntu 22.04 / 24.04.
#
#   1. Put the project at /opt/oscar (git clone, or upload it).
#   2. Put your .env and config files there (see deploy/DEPLOY.md).
#   3. Run:  sudo bash /opt/oscar/deploy/setup.sh your.domain.com
#
# Safe to run again (e.g. after updating the code).
set -euo pipefail

DOMAIN="${1:-}"
APP_DIR=/opt/oscar
APP_USER=oscar

if [[ -z "$DOMAIN" ]]; then echo "usage: sudo bash $0 your.domain.com"; exit 1; fi
if [[ $EUID -ne 0 ]]; then echo "Run with sudo."; exit 1; fi
if [[ ! -f "$APP_DIR/app/main.py" ]]; then echo "Project not found in $APP_DIR"; exit 1; fi
if [[ ! -f "$APP_DIR/.env" ]]; then echo "Missing $APP_DIR/.env (copy .env.example and fill it in)"; exit 1; fi

# the helper that sets the dashboard password (stores only a hash)
install -m 755 "$APP_DIR/deploy/set-password.py" /usr/local/bin/oscar-set-password
grep -qE '^DASHBOARD_PASSWORD(_HASH)?=.+' "$APP_DIR/.env" || { echo "Set a dashboard password first:  sudo oscar-set-password"; exit 1; }
grep -q '^SESSION_SECRET=.\+' "$APP_DIR/.env" || { echo "Set SESSION_SECRET in .env first (e.g. output of: openssl rand -hex 32)."; exit 1; }

if ! swapon --show | grep -q . ; then
  echo "==> Adding 2 GB swap (small VMs like Azure B1s have only 1 GB RAM)"
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> Installing system packages"
apt-get update -y
apt-get install -y python3 python3-venv python3-pip curl debian-keyring debian-archive-keyring apt-transport-https ufw

if ! command -v caddy >/dev/null; then
  echo "==> Installing Caddy (HTTPS reverse proxy)"
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -y && apt-get install -y caddy
fi

echo "==> App user and folders"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$APP_DIR/data" "$APP_DIR/config"

echo "==> Python environment"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip -q
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt" -q

chown -R "$APP_USER:$APP_USER" "$APP_DIR"
# root does the code updates (git pull) even though the files belong to the app user
git config --global --get-all safe.directory | grep -qx "$APP_DIR" || git config --global --add safe.directory "$APP_DIR"
chmod 600 "$APP_DIR/.env"
chmod 700 "$APP_DIR/config" "$APP_DIR/data"

echo "==> Service"
cp "$APP_DIR/deploy/oscar.service" /etc/systemd/system/oscar.service
systemctl daemon-reload
systemctl enable oscar
systemctl restart oscar

echo "==> HTTPS for $DOMAIN"
sed "s/YOUR_DOMAIN/$DOMAIN/" "$APP_DIR/deploy/Caddyfile" > /etc/caddy/Caddyfile
systemctl reload caddy || systemctl restart caddy

echo "==> Firewall (SSH, HTTP, HTTPS only)"
ufw allow OpenSSH >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null

echo "==> Waiting for the app to start"
for _ in $(seq 1 30); do curl -fsS http://127.0.0.1:8000/healthz >/dev/null 2>&1 && break; sleep 1; done
if curl -fsS http://127.0.0.1:8000/healthz >/dev/null; then
  echo
  echo "Done. Open https://$DOMAIN and sign in with your dashboard password."
  echo "Logs:    sudo journalctl -u oscar -f"
  echo "Restart: sudo systemctl restart oscar"
else
  echo "The app didn't start. Check: sudo journalctl -u oscar -n 50"
  exit 1
fi
