# Secrets & keys — Hermes-aligned (BYOK)

NARNA does **not** require a company OpenRouter key. Users bring their own LLM keys (Hermes/OpenClaw model).

## User keys (not GitHub secrets)

| Where | What |
|-------|------|
| Ask UI → “Add LLM key” | OpenRouter / OpenAI / Ollama key in browser localStorage |
| `/settings/models` | Persist BYO on org (any plan including Free) |

## GitHub Actions — deploy only

| Secret | Required value |
|--------|----------------|
| `VPS_HOST` | `46.62.163.209` (host only, or `root@46.62.163.209`) |
| `VPS_SSH_KEY` | Full OpenSSH **private** key PEM/OpenSSH text (the `hetzner_963x_nopass` key, including `BEGIN`/`END` lines). Must match a public key in `/root/.ssh/authorized_keys` on the VPS. |
| `VPS_SSH_USER` | `root` (optional if `VPS_HOST` already includes `user@`) |

These three are the only secrets required for deploy SSH. Channel/email secrets are optional (empty = no-op patch).

### Fix “Permission denied (publickey)”

1. On a machine that already has VPS access, authorize the GitHub Actions deploy public key:

```bash
# From the machine that can SSH today (replace KEY.pub with your deploy public key file):
ssh root@46.62.163.209 'mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys' < /path/to/deploy_key.pub
```

Or one-liner if you have the public key string:

```bash
PUB='ssh-ed25519 AAAA… github-actions-deploy@narna'
ssh root@46.62.163.209 "mkdir -p ~/.ssh && chmod 700 ~/.ssh && grep -qxF '$PUB' ~/.ssh/authorized_keys || echo '$PUB' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

2. Set / refresh GitHub Actions secrets (repo → Settings → Secrets and variables → Actions):

```bash
# Private key file must be the pair of the public key you just authorized:
gh secret set VPS_HOST --body '46.62.163.209'
gh secret set VPS_SSH_USER --body 'root'
gh secret set VPS_SSH_KEY < /path/to/deploy_key   # private key file
```

3. Re-run **Deploy VPS Ask Agent** (`workflow_dispatch` or push to `main` under watched paths). The Setup SSH step prints the public key + fingerprint used by Actions — that exact line must appear in `authorized_keys`.

**P0 checklist:** [`docs/P0-NEEDS.md`](./P0-NEEDS.md) — Telegram token + crypto wallet confirm.

Optional channel bot tokens (only if you run NARNA’s shared Telegram/Discord bots for users who chat there without the web UI):

| Secret | Purpose |
|--------|---------|
| `TELEGRAM_BOT_TOKEN` | Shared Telegram bot |
| `DISCORD_BOT_TOKEN` | Shared Discord bot |
| `SLACK_BOT_TOKEN` | Shared Slack bot |
| Twilio trio | Shared WhatsApp |
| `X_BEARER_TOKEN` / `X_API_SECRET` | X Account Activity API |
| `FB_PAGE_ACCESS_TOKEN` / `FB_VERIFY_TOKEN` | Facebook Messenger |
| `IG_PAGE_ACCESS_TOKEN` | Instagram Messaging (Meta) |
| `YOUTUBE_API_KEY` / `YOUTUBE_OAUTH_TOKEN` | YouTube comment replies |

Webhook URLs: `./scripts/vps_social_webhooks.sh`

**Do not set `OPENROUTER_API_KEY` on the server** unless you explicitly want a company-paid demo model (not Hermes-default).

## Optional agent runtime (self-host / local)

| Env | Purpose |
|-----|---------|
| `UAP_SHELL_BACKEND` | `local` (desktop default) · `docker` (VPS default) · `ssh` · `modal` · `daytona` |
| `UAP_SHELL_FALLBACK_LOCAL` | `1` — if docker daemon missing, fall back to local (off by default) |
| `UAP_SHELL_DOCKER` | Operator flag: mount `/var/run/docker.sock` for docker shell (security risk — documented) |
| `UAP_SHELL_REQUIRE_APPROVAL` | `1` to require `approved=true` on `shell_exec` |
| `UAP_SHELL_SSH_HOST` / `UAP_SHELL_SSH_USER` | SSH backend |
| `UAP_MODAL_TOKEN` / `UAP_MODAL_APP` | Modal sandbox exec stub (opt-in BYOK URL) |
| `UAP_MODAL_EXEC_URL` | Override Modal exec HTTP endpoint — **required for real Modal** |
| `UAP_DAYTONA_API_KEY` / `UAP_DAYTONA_WORKSPACE_ID` | Daytona exec stub (opt-in) |
| `UAP_DAYTONA_API_URL` | Default `https://api.daytona.io` |
| `UAP_OPENAI_API_KEY` | Whisper STT + TTS outbound (BYOK) |
| `UAP_GATEWAY_VOICE_REPLY` | `1` — reply to Telegram voice memos with TTS voice notes |
| `UAP_GATEWAY_PAIRING` | Gateway profile defaults `1`; API process may keep `0` for webhooks |
| `UAP_SKILL_HUB_INDEX_URL` | Public skill index JSON URL (or local path) for `hub-sync` |
| `UAP_SKILL_HUB_AUTOPUBLISH` | `1` — publish skill to local hub when Ask DQS≥80 |
| `UAP_JOB_DELIVER_AUDIO` | `1` — job delivery prefers Telegram `sendVoice` when `audioPath` set |
| `UAP_BROWSER_ENABLED` | `1` on VPS — Playwright browser tools |
| `INSTALL_BROWSER` | Docker build arg `1` — install Chromium in API image |

TUI: `pip install 'narna[tui]'` then `narna tui`. Compose gateway: `docker compose --profile gateway up -d`.

Skills Hub: `narna skills hub-sync --url …` · `narna skills export-zip` · `POST /v1/agent/skills/hub/sync`.

Workflow: `.github/workflows/deploy-vps.yml`
