"""Thin async client for the Devin v1 API.

Only the endpoints we need:

* ``POST /v1/sessions`` to create a session
* ``POST /v1/sessions/{session_id}/message`` to forward additional messages
* ``GET  /v1/sessions/{session_id}`` to poll for new Devin replies

Reference: https://docs.devin.ai/api-reference/v1
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class CreatedSession:
    session_id: str
    url: str


@dataclass(frozen=True)
class SessionMessage:
    event_id: str
    type: str
    message: str
    timestamp: str
    username: str | None


@dataclass(frozen=True)
class SessionDetails:
    session_id: str
    status: str
    status_enum: str | None
    messages: list[SessionMessage]


class DevinClient:
    """Async wrapper around the Devin API."""

    def __init__(self, api_key: str, base_url: str = "https://api.devin.ai") -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        self._client = httpx.AsyncClient(timeout=30.0)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def create_session(self, prompt: str, *, title: str | None = None) -> CreatedSession:
        payload: dict[str, Any] = {"prompt": prompt}
        if title:
            payload["title"] = title[:200]
        resp = await self._client.post(
            f"{self._base_url}/v1/sessions",
            json=payload,
            headers=self._headers,
        )
        resp.raise_for_status()
        data = resp.json()
        return CreatedSession(session_id=data["session_id"], url=data["url"])

    async def send_message(self, session_id: str, message: str) -> dict[str, Any] | None:
        resp = await self._client.post(
            f"{self._base_url}/v1/sessions/{session_id}/message",
            json={"message": message},
            headers=self._headers,
        )
        resp.raise_for_status()
        if resp.text.strip() in ("", "null"):
            return None
        return resp.json()

    async def get_session(self, session_id: str) -> SessionDetails:
        resp = await self._client.get(
            f"{self._base_url}/v1/sessions/{session_id}",
            headers=self._headers,
        )
        resp.raise_for_status()
        data = resp.json()
        messages = [
            SessionMessage(
                event_id=m["event_id"],
                type=m.get("type", ""),
                message=m.get("message", ""),
                timestamp=m.get("timestamp", ""),
                username=m.get("username"),
            )
            for m in data.get("messages", [])
        ]
        return SessionDetails(
            session_id=data["session_id"],
            status=data.get("status", ""),
            status_enum=data.get("status_enum"),
            messages=messages,
        )
