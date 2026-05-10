"""Configure the Telegram webhook to point at the deployed bridge.

Usage:

    python scripts/set_webhook.py https://my-app.fly.dev

Reads ``TELEGRAM_BOT_TOKEN`` and ``WEBHOOK_SECRET`` from the environment.
"""

from __future__ import annotations

import asyncio
import os
import sys

from telegram_devin_bridge.telegram_client import TelegramClient


async def main(base_url: str) -> None:
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    secret = os.environ.get("WEBHOOK_SECRET")
    client = TelegramClient(token)
    try:
        webhook_url = f"{base_url.rstrip('/')}/webhook"
        result = await client.set_webhook(webhook_url, secret_token=secret)
        print(f"setWebhook -> {result}")
        info = await client.get_me()
        print(f"getMe     -> {info}")
    finally:
        await client.aclose()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python scripts/set_webhook.py <https-base-url>")
    asyncio.run(main(sys.argv[1]))
