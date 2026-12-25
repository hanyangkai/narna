# Secrets & keys — Hermes-aligned (BYOK)

NARNA does **not** require a company OpenRouter key. Users may bring their own LLM keys. Hosted Ask/agent uses the free Gemini key already used by Nana Shop when the user has no key.

## User keys (not GitHub secrets)

| Where | What |
|-------|------|
| Ask UI → “Add LLM key” | OpenRouter / OpenAI / Ollama key in browser localStorage |
| `/settings/models` | Persist BYO on org (any plan including Free) |

## GitHub Actions — deploy only

| Secret | Purpose |
|--------|---------|
| `VPS_HOST` | `46.62.163.209` |
| `VPS_SSH_KEY` | Deploy-only key (`narna_gha_deploy`). On the VPS it is pinned in root's `authorized_keys` to `restrict,command="/usr/local/sbin/narna-ci-deploy"` (source `ops/deploy/narna-ci-deploy`), so it can only deploy. Do **not** use the root key `hetzner_963x_nopass` here: it also opens the 99X server. |
| `VPS_SSH_USER` | `root` (optional) |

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
| `NARNA_GOOGLE_CLIENT_ID` / `NARNA_GOOGLE_CLIENT_SECRET` | Google OAuth — Universal Connect **and** “Sign in with Google” (add auth callback URI) |
| `NARNA_CLIENT_ID` / `NARNA_CLIENT_SECRET` | “Sign in with GitHub” (Actions forbids secret names `GITHUB_*`) |
| `NARNA_AUTH_GOOGLE_CLIENT_ID` / `NARNA_AUTH_GOOGLE_CLIENT_SECRET` | Optional Google client dedicated to account login |
| `NARNA_AUTH_OAUTH_REDIRECT` | Optional; use `https://api.narna.org/v1/auth/oauth/{provider}/callback` |

Auth callback URIs to register at Google/GitHub:

- `https://api.narna.org/v1/auth/oauth/google/callback` (Google sign-in and Google connectors)
- `https://api.narna.org/v1/auth/oauth/github/callback`
- `https://api.narna.org/v1/connect/oauth/callback` (Microsoft, Slack, Notion, and the other non-Google OAuth apps)

Webhook URLs: `./scripts/vps_social_webhooks.sh`

Hosted Ask/agent reads `NANA_GEMINI_API_KEY` and, as fallback, `NANA_OPENROUTER_API_KEY` from the VPS `.env`. **Do not set `OPENROUTER_API_KEY` on the server** unless you explicitly want a company-paid demo model.

## Optional agent runtime (self-host / local)

| Env | Purpose |
|-----|---------|
| `UAP_SHELL_BACKEND` | `local` (desktop default) · `docker` (VPS default) · `ssh` · `modal` · `daytona` |
| `UAP_SHELL_FALLBACK_LOCAL` | `1` — if docker daemon missing, fall back to local (off by default) |
| `UAP_SHELL_DOCKER` | Operator flag: mount `/var/run/docker.sock` for docker shell (security risk — documented) |
| `UAP_TENANT_SANDBOX` | `docker` on the VPS — company jobs, scheduled jobs, and shell run in a per-tenant container |
| `UAP_SANDBOX_MAX` | How many tenant containers may run at once (default `2`) |
| `UAP_SANDBOX_MEMORY` / `UAP_SANDBOX_CPUS` | Per-container limit (default `512m` and `0.5`) |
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
