# MacBook deploy — Nana Shop on shared VPS (do not touch 99X)

VPS `46.62.163.209` co-hosts **99x.exchange** and **narna.org**.  
GitHub Actions SSH is broken; deploy from your MacBook with the working Hetzner key.

**Rules:** never edit nginx files whose `server_name` contains `99x`. Never restart unrelated compose projects. After every step, `curl -sI https://99x.exchange` must stay **200**.

## 0) Prereqs on MacBook

```bash
cd ~/path/to/narna
git fetch origin && git checkout cursor/shop-demo-reviewer-login-5764   # or merge to main first
# Key that already SSHs to the VPS:
export SSH_KEY="$HOME/.ssh/hetzner_963x_nopass"   # or .deploy-secrets/hetzner_963x_nopass
export HOST=root@46.62.163.209
ssh -i "$SSH_KEY" -o BatchMode=yes "$HOST" 'echo ok'
```

DNS (registrar / dns-parking) **before** certbot:

```text
A  app.narna.org  →  46.62.163.209
```

## 1) Read-only inventory (STOP if 99X looks wrong)

```bash
ssh -i "$SSH_KEY" "$HOST" 'bash -s' <<'EOF'
set -e
echo "=== hostname / uptime ==="
hostname; uptime
echo "=== docker (nana vs other) ==="
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}' || true
echo "=== nginx sites ==="
ls -la /etc/nginx/sites-enabled/
echo "=== narna server_names only ==="
grep -R "server_name" /etc/nginx/sites-enabled/*narna* 2>/dev/null || true
echo "=== 99x server_names (read-only) ==="
grep -R "server_name" /etc/nginx/sites-enabled/*99x* 2>/dev/null || grep -R "99x.exchange" /etc/nginx/sites-enabled/ 2>/dev/null || true
echo "=== listening ports ==="
ss -lntp | head -40
echo "=== /opt/narna present? ==="
ls -la /opt/narna 2>/dev/null | head || echo "no /opt/narna"
EOF
curl -sI https://99x.exchange | head -5
```

If anything about 99X looks unexpected, **stop** and do not deploy.

## 2) Deploy Nana only (`/opt/narna` + compose api/web)

```bash
HOST="$HOST" SSH_KEY="$SSH_KEY" ./scripts/deploy_vps_agent.sh
curl -sI https://99x.exchange | head -3
curl -sS https://api.narna.org/v1/health | head -c 200; echo
curl -sS https://api.narna.org/v1/shop/presets | head -c 200; echo
```

Expect shop presets JSON (not 404) after a successful rebuild.

## 3) HTTPS for `app.narna.org` only (new site file)

On the VPS (script creates **only** `/etc/nginx/sites-available/app.narna.org`):

```bash
scp -i "$SSH_KEY" ops/app-narna-org-nginx.conf ops/setup_app_narna_org.sh "$HOST:/opt/narna/ops/"
ssh -i "$SSH_KEY" "$HOST" 'bash /opt/narna/ops/setup_app_narna_org.sh'
curl -sI https://99x.exchange | head -3
curl -sI https://app.narna.org | head -5
```

## 4) Demo reviewer account + mock data

Use the API key for `demo-review@narna.org` (already created on production).  
Set password via env — **do not commit**:

```bash
export API_BASE=https://api.narna.org
export DEMO_API_KEY='uap_live_…'          # from your secure note / prior terminal
export DEMO_PASSWORD="$(openssl rand -base64 24)"
echo "PASSWORD (terminal only): $DEMO_PASSWORD"
python3 scripts/seed_marketplace_reviewer_shop.py
```

Login: **https://app.narna.org/** — email `demo-review@narna.org` + that password.

## 5) Final checks

```bash
curl -sI https://99x.exchange | head -3
curl -sI https://app.narna.org | head -5
curl -sS -X POST https://api.narna.org/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d "{\"email\":\"demo-review@narna.org\",\"password\":\"$DEMO_PASSWORD\"}" | head -c 200; echo
```
