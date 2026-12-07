#!/usr/bin/env bash
# One-time host bootstrap for usama.theaiplusplus.com.
#
# Run as root ON THE VPS, from the checked-out app directory, exactly once per
# new host. Routine releases never run this: they use deploy/deploy.sh as the
# unprivileged `usamaapp` user (see .github/workflows/deploy.yml).
#
#   sudo ./deploy/bootstrap-vps.sh
#
# It is idempotent: re-running only re-installs the same files and re-checks
# configs. It never touches other vhosts or other services on the box.
set -euo pipefail

APP_DIR="/var/www/usama-outreach"
APP_USER="usamaapp"
DOMAIN="usama.theaiplusplus.com"
PORT="8055"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

[[ "$(id -u)" -eq 0 ]] || { echo "run as root" >&2; exit 1; }

say() { printf '\033[36m[bootstrap]\033[0m %s\n' "$*"; }

# --- 1. service account ------------------------------------------------------
# Unprivileged, no login password, own home OUTSIDE the deploy tree so that a
# `rsync --delete` release can never remove ~/.ssh/authorized_keys.
if ! id "$APP_USER" >/dev/null 2>&1; then
  say "creating $APP_USER"
  useradd --create-home --home-dir "/home/$APP_USER" \
          --shell /bin/bash --comment "outreach deploy" "$APP_USER"
fi
usermod -d "/home/$APP_USER" "$APP_USER"
install -d -m 0755 -o "$APP_USER" -g "$APP_USER" "/home/$APP_USER"

# --- 2. privileged wrapper + sudoers ----------------------------------------
say "installing usama-outreach-ctl"
install -m 0755 -o root -g root "$HERE/usama-outreach-ctl" \
        /usr/local/sbin/usama-outreach-ctl

say "installing sudoers rule"
visudo -cf "$HERE/sudoers-usamaapp"
install -m 0440 -o root -g root "$HERE/sudoers-usamaapp" \
        /etc/sudoers.d/usamaapp-outreach
visudo -c >/dev/null

# --- 3. systemd unit --------------------------------------------------------
say "installing usama-outreach.service"
install -m 0644 -o root -g root "$HERE/usama-outreach.service" \
        /etc/systemd/system/usama-outreach.service
systemctl daemon-reload
systemctl enable usama-outreach

# --- 4. system Chrome for CDP ----------------------------------------------
# The API drives Instagram through CDP, so it needs a browser on the host.
# Only the system Chrome is installed (not Playwright's bundled Chromium):
# `playwright install` is never required because we connect over CDP.
say "installing Chrome + chrome-cdp.service"
if ! command -v google-chrome >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  curl -fsSL -o /tmp/chrome.deb \
    https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
  apt-get install -y -qq /tmp/chrome.deb
  rm -f /tmp/chrome.deb
fi
install -d -m 0700 -o "$APP_USER" -g "$APP_USER" "$APP_DIR/data/chrome-profile"
install -d -m 0750 -o "$APP_USER" -g "$APP_USER" \
        "$APP_DIR/data/chrome-xdg/config" "$APP_DIR/data/chrome-xdg/cache"
install -m 0644 -o root -g root "$HERE/chrome-cdp.service" \
        /etc/systemd/system/chrome-cdp.service
systemctl daemon-reload
systemctl enable chrome-cdp
systemctl restart chrome-cdp

# --- 5. dashboard login -----------------------------------------------------
# Authentication lives in the app (session cookie + themed login screen), so the
# only host-level job is making sure a password exists in .env. On a fresh host
# a random one is generated and printed once; on an existing host the current
# hash is left untouched so redeploys never log the operator out.
ENV_FILE="$APP_DIR/.env"
if [[ -f "$ENV_FILE" ]] && grep -qE '^AUTH_PASSWORD_HASH=.+' "$ENV_FILE"; then
  say "dashboard password already configured — leaving it alone"
else
  GENERATED_PW="$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)"
  # Hashed with the system python so this works on a fresh host before any
  # virtualenv exists. Format and iteration count must stay in sync with
  # apps/api/auth.py (PBKDF2_ITERATIONS).
  HASH="$(python3 - "$GENERATED_PW" <<'PY'
import hashlib, secrets, sys
pw = sys.argv[1]
salt = secrets.token_hex(16)
dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 240_000)
print(f"pbkdf2_sha256$240000${salt}${dk.hex()}")
PY
)"
  if [[ -z "$HASH" ]]; then
    say "WARNING: could not hash a password. Create .env by hand, then run:"
    say "         .venv/bin/python -m apps.api.auth hash 'your-password'"
    say "         and put the result in AUTH_PASSWORD_HASH="
  else
    install -d -o "$APP_USER" -g "$APP_USER" "$APP_DIR"
    touch "$ENV_FILE"
    sed -i '/^AUTH_USERNAME=/d;/^AUTH_PASSWORD_HASH=/d' "$ENV_FILE"
    printf 'AUTH_USERNAME=%s\nAUTH_PASSWORD_HASH=%s\n' "$APP_USER" "$HASH" >> "$ENV_FILE"
    chown "$APP_USER:$APP_USER" "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    say "---------------------------------------------"
    say "  dashboard user:     $APP_USER"
    say "  dashboard password: $GENERATED_PW"
    say "  (shown once — rotate with:"
    say "   cd $APP_DIR && .venv/bin/python -m apps.api.auth hash 'newpass')"
    say "---------------------------------------------"
  fi
fi

# --- 6. nginx vhost + TLS ---------------------------------------------------
say "installing nginx vhost for $DOMAIN"
install -m 0644 -o root -g root "$HERE/nginx-$DOMAIN.conf" \
        "/etc/nginx/sites-available/$DOMAIN"
ln -sfn "/etc/nginx/sites-available/$DOMAIN" "/etc/nginx/sites-enabled/$DOMAIN"
nginx -t
systemctl reload nginx

if [[ ! -d "/etc/letsencrypt/live/$DOMAIN" ]]; then
  say "requesting certificate for $DOMAIN"
  certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos \
          --register-unsafely-without-email --redirect
fi

# --- 7. app tree + env ------------------------------------------------------
if [[ ! -d "$APP_DIR" ]]; then
  say "WARNING: $APP_DIR does not exist yet — ship a release first"
else
  install -d -o "$APP_USER" -g "$APP_USER" "$APP_DIR/data" \
          "$APP_DIR/data/artifacts" "$APP_DIR/data/exports" \
          "$APP_DIR/logs" "$APP_DIR/config"
  chown -R "$APP_USER:$APP_USER" "$APP_DIR"

  if [[ ! -f "$APP_DIR/.env" ]]; then
    say "no .env yet — create it from .env.example BEFORE the first start:"
    say "  \$EDITOR $APP_DIR/.env   # DEEPSEEK_API_KEY, API_PORT=$PORT, DRY_RUN=true"
  fi
  chmod 600 "$APP_DIR/.env" 2>/dev/null || true
fi

# --- 8. deploy key ----------------------------------------------------------
KEYS="/home/$APP_USER/.ssh/authorized_keys"
if [[ ! -s "$KEYS" ]]; then
  say "WARNING: no authorized_keys for $APP_USER yet."
  say "         paste the public key of the GitHub Actions deploy key there:"
  say "         install -d -m 0700 -o $APP_USER -g $APP_USER /home/$APP_USER/.ssh"
  say "         printf '%s\n' 'ssh-ed25519 AAAA...' > $KEYS && chmod 600 $KEYS"
fi

say "bootstrap complete — start with: systemctl start usama-outreach"
say "health: curl -fsS http://127.0.0.1:$PORT/api/health"
