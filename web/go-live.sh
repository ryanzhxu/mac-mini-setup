#!/bin/bash
# First deploy of the dashboard, or a password change. Run it in your own
# Terminal. The password is hidden as you type and reaches wrangler on stdin
# only. Running it again also signs every browser out.
set -euo pipefail
cd "$(dirname "$0")"

KEYS="$HOME/.config/cloudflare/mini-admin-worker-service-token.env"
[ -f "$KEYS" ] || { echo "missing $KEYS"; exit 1; }
. "$KEYS"

read -rsp "Dashboard password (12+ characters, from your password manager): " PASSWORD; echo
read -rsp "Again: " AGAIN; echo
[ "$PASSWORD" = "$AGAIN" ] || { echo "they do not match"; exit 1; }
[ "${#PASSWORD}" -ge 12 ] || { echo "too short"; exit 1; }

unset CLOUDFLARE_API_TOKEN   # never use the broad token in your shell
echo "--- sign in: a browser window opens, click Allow"
wrangler login
trap 'wrangler logout || echo "run: wrangler logout"' EXIT

# Until the secrets below are set the page refuses every login.
wrangler deploy
put() { printf '%s' "$2" | wrangler secret put "$1"; }
put DASHBOARD_PASSWORD "$PASSWORD"
put SESSION_SECRET "$(openssl rand -hex 32)"
put ACCESS_CLIENT_ID "$ACCESS_CLIENT_ID"
put ACCESS_CLIENT_SECRET "$ACCESS_CLIENT_SECRET"

echo "Live: https://mini.ryanxu.dev"
