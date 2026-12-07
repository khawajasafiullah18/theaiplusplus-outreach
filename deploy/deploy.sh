#!/usr/bin/env bash
# Server-side deploy step. Idempotent: safe to run on every push.
#
# Invoked over SSH by .github/workflows/deploy.yml as the unprivileged
# `usamaapp` user. It only touches /var/www/usama-outreach; the restart is the
# single privileged action and is scoped by /etc/sudoers.d/usamaapp-outreach.
#
#   ./deploy/deploy.sh            # install deps + restart + health check
#   ./deploy/deploy.sh --no-restart
set -euo pipefail

APP_DIR="/var/www/usama-outreach"
PORT="8055"
HEALTH="http://127.0.0.1:${PORT}/api/health"
SERVICE="usama-outreach"
RESTART=1
[[ "${1:-}" == "--no-restart" ]] && RESTART=0

cd "$APP_DIR"

say() { printf '\033[36m[deploy]\033[0m %s\n' "$*"; }

# --- runtime directories (never deleted by a deploy) -------------------------
mkdir -p data/artifacts data/exports logs config

if [[ ! -f .env ]]; then
  say "no .env found — copying .env.example (dry run, no LLM key)"
  cp .env.example .env
  chmod 600 .env
fi

# --- virtualenv --------------------------------------------------------------
if [[ ! -x .venv/bin/python ]]; then
  say "creating virtualenv"
  python3 -m venv .venv
fi

say "installing dependencies (headless set: no playwright/chromium)"
# The deployment host has no Chrome and very little free disk; the API is built
# to boot without the browser stack. Use requirements.txt on a host that needs
# live browser work.
TMPDIR="${TMPDIR:-/tmp}" .venv/bin/pip install --quiet --upgrade pip
TMPDIR="${TMPDIR:-/tmp}" .venv/bin/pip install --quiet --no-cache-dir \
  -r requirements-server.txt

# --- sanity: fail before restarting a working service ------------------------
say "import check"
.venv/bin/python - <<'PY'
import sys
from apps.api.main import app           # noqa: F401  (imports the whole graph)
from apps.api.services import templates as tpl
print("  app import ok; templates on disk:", len(tpl.list_templates()))
PY

if [[ ! -f apps/web/dist/index.html ]]; then
  say "WARNING: apps/web/dist/index.html is missing — the API will answer"
  say "         /api/* but the dashboard will 404. Build the UI locally or let CI"
  say "         ship it (the deploy workflow builds it before rsync)."
fi

# --- restart -----------------------------------------------------------------
if [[ "$RESTART" == "1" ]]; then
  say "restarting ${SERVICE}"
  sudo -n /usr/bin/systemctl restart "${SERVICE}"

  for i in $(seq 1 30); do
    if curl -fsS --max-time 2 "$HEALTH" >/dev/null 2>&1; then
      say "healthy after ${i}s: $(curl -fsS --max-time 3 "$HEALTH" | head -c 200)"
      say "done"
      exit 0
    fi
    sleep 1
  done

  say "health check FAILED — last 40 log lines:"
  sudo -n /usr/bin/journalctl -u "${SERVICE}" -n 40 --no-pager || true
  exit 1
fi

say "skipped restart (--no-restart)"
