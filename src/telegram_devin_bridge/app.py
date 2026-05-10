"""FastAPI entrypoint exposing a Telegram webhook."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request, status

from .bridge import Bridge
from .config import Settings

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs full request URLs at INFO level, which would leak the
    # Telegram bot token (it lives in the URL path). Always quiet it down.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        bridge = Bridge(settings)
        app.state.bridge = bridge
        try:
            me = await bridge.telegram.get_me()
            bot = me.get("result", {})
            logger.info("Bot ready: @%s (id=%s)", bot.get("username"), bot.get("id"))
        except Exception:  # noqa: BLE001
            logger.exception("Failed to call Telegram getMe at startup")
        try:
            yield
        finally:
            await bridge.aclose()

    app = FastAPI(title="Telegram <-> Devin Bridge", lifespan=lifespan)

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"status": "ok", "service": "telegram-devin-bridge"}

    @app.get("/healthz")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/webhook")
    async def webhook(
        request: Request,
        x_telegram_bot_api_secret_token: str | None = Header(default=None),
    ) -> dict[str, Any]:
        bridge: Bridge = request.app.state.bridge
        expected_secret = bridge.settings.webhook_secret
        if expected_secret and x_telegram_bot_api_secret_token != expected_secret:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="invalid webhook secret",
            )
        update = await request.json()
        try:
            await bridge.handle_update(update)
        except Exception:  # noqa: BLE001
            logger.exception("Failed handling Telegram update")
        return {"ok": True}

    return app


app = create_app()
