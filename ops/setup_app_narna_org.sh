#!/usr/bin/env bash
# Run ON the VPS as root after:
#   1) DNS A record: app.narna.org → this server's public IP (46.62.163.209)
#   2) Shop SPA + API deployed (docker compose web+api healthy)
set -euo pipefail

DOMAIN=app.narna.org
EMAIL="${CERTBOT_EMAIL:-ed@narna.org}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CONF_SRC="$ROOT/ops/app-narna-org-nginx.conf"
CONF_DST="/etc/nginx/sites-available/${DOMAIN}"

if [[ ! -f "$CONF_SRC" ]]; then
  echo "missing $CONF_SRC" >&2
  exit 2
fi

# Discover local web upstream (prefer existing narna.org proxy_pass)
UPSTREAM="$(grep -RhoE 'proxy_pass http://127\.0\.0\.1:[0-9]+' /etc/nginx/sites-enabled 2>/dev/null | head -1 | sed 's/proxy_pass //;s/;//' || true)"
UPSTREAM="${UPSTREAM:-http://127.0.0.1:8080}"

tmp="$(mktemp)"
sed "s|http://127.0.0.1:8080|${UPSTREAM}|g" "$CONF_SRC" > "$tmp"
install -m 0644 "$tmp" "$CONF_DST"
rm -f "$tmp"
ln -sfn "$CONF_DST" "/etc/nginx/sites-enabled/${DOMAIN}"

# First issue: HTTP-only server block so certbot can answer ACME
if [[ ! -d "/etc/letsencrypt/live/${DOMAIN}" ]]; then
  cat > "$CONF_DST" <<EOF
server {
  listen 80;
  listen [::]:80;
  server_name ${DOMAIN};
  location /.well-known/acme-challenge/ { root /var/www/html; }
  location / {
    proxy_pass ${UPSTREAM};
    proxy_set_header Host \$host;
    proxy_set_header X-Forwarded-Proto \$scheme;
    proxy_set_header X-Real-IP \$remote_addr;
  }
}
EOF
  nginx -t
  systemctl reload nginx
  certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "$EMAIL" --redirect
else
  nginx -t
  systemctl reload nginx
fi

echo "OK https://${DOMAIN}/ — ShopApp mounts at / on this host"
curl -fsS -o /dev/null -w "https://${DOMAIN}/ → %{http_code}\n" "https://${DOMAIN}/" || true
