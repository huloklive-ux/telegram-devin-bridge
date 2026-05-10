# telegram-devin-bridge

A small FastAPI service that lets you chat with [Devin](https://devin.ai) from
Telegram. Each Telegram chat is mapped to one Devin session: send a message
to your bot, and the bridge forwards it to Devin via the
[Devin v1 API](https://docs.devin.ai/api-reference/v1). Devin's replies are
polled and posted back to the chat.

## Features

- Webhook-based Telegram bot (no long polling — works great on Fly.io)
- One Devin session per Telegram chat, persisted in SQLite
- Background polling forwards new `devin_message` events back to Telegram
- Commands: `/start`, `/help`, `/new <prompt>`, `/status`, `/end`
- Webhook signature check via Telegram's `X-Telegram-Bot-Api-Secret-Token`

## Quick start

### 1. Create a Telegram bot

Open [@BotFather](https://t.me/BotFather), run `/newbot`, follow the prompts,
and copy the token.

### 2. Get a Devin API key

Go to [app.devin.ai/settings/api-keys](https://app.devin.ai/settings/api-keys)
and create a new key.

### 3. Configure environment

```bash
cp .env.example .env
# edit .env and fill in TELEGRAM_BOT_TOKEN, DEVIN_API_KEY, WEBHOOK_SECRET
```

### 4. Run locally

```bash
uv sync
uv run python -m telegram_devin_bridge
```

To expose your local server to Telegram for development, use a tunnel
(`cloudflared`, `ngrok`, etc.) and point the webhook at
`https://<tunnel>/webhook`.

### 5. Register the webhook

```bash
uv run python scripts/set_webhook.py https://your-deploy-url
```

## Deploying to Fly.io

The repo includes a `Dockerfile` and `fly.toml`. After installing
[`flyctl`](https://fly.io/docs/flyctl/) and running `fly auth login`:

```bash
fly launch --no-deploy --copy-config
fly volume create state --region <your-region> --size 1
fly secrets set \
  TELEGRAM_BOT_TOKEN=... \
  DEVIN_API_KEY=... \
  WEBHOOK_SECRET=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
fly deploy
uv run python scripts/set_webhook.py https://<app-name>.fly.dev
```

## Commands

| Command          | Description                                                     |
| ---------------- | --------------------------------------------------------------- |
| `/start`, `/help`| Show help text                                                  |
| `/new <prompt>`  | Forget the current chat's session and start a new Devin session |
| `/status`        | Show the current session's id, status, and message count        |
| `/end`           | Forget the current chat's session (Devin session keeps running) |

Any plain message is forwarded to the chat's active Devin session, creating a
new session on first use.
