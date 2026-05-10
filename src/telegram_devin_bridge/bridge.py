"""Core bridge logic between Telegram chats and Devin sessions."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from .config import Settings
from .devin_client import DevinClient, SessionDetails
from .storage import Storage
from .telegram_client import TelegramClient

logger = logging.getLogger(__name__)


HELP_TEXT = (
    "Halo! Saya jembatan antara Telegram dan Devin.\n\n"
    "Setiap chat memiliki satu sesi Devin yang sedang aktif. Pesan apa pun yang "
    "kamu kirim akan diteruskan ke Devin, dan balasan Devin akan dikirim balik "
    "ke chat ini.\n\n"
    "Perintah:\n"
    "/start — kirim pesan sambutan ini\n"
    "/new <prompt> — mulai sesi Devin baru dengan prompt awal\n"
    "/status — lihat status sesi yang sedang aktif\n"
    "/end — lupakan sesi yang sedang aktif (sesi Devin tetap berjalan)\n"
    "/help — tampilkan bantuan ini"
)


class Bridge:
    """Owns the Telegram + Devin clients and orchestrates message flow.

    A single ``Bridge`` is created at FastAPI startup and shared across all
    incoming webhook requests. Background tasks (one per chat) poll the
    associated Devin session for new replies.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._storage = Storage(settings.db_path)
        self._telegram = TelegramClient(settings.telegram_bot_token)
        self._devin = DevinClient(settings.devin_api_key, settings.devin_api_base)
        self._poll_tasks: dict[int, asyncio.Task[None]] = {}
        self._poll_lock = asyncio.Lock()

    async def aclose(self) -> None:
        for task in list(self._poll_tasks.values()):
            task.cancel()
        await self._telegram.aclose()
        await self._devin.aclose()

    @property
    def telegram(self) -> TelegramClient:
        return self._telegram

    @property
    def settings(self) -> Settings:
        return self._settings

    # ------------------------------------------------------------------
    # Telegram update handling
    # ------------------------------------------------------------------

    async def handle_update(self, update: dict[str, Any]) -> None:
        message = update.get("message")
        if not message:
            return
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            return
        text = message.get("text") or message.get("caption") or ""
        message_id = message.get("message_id")
        if not text:
            await self._telegram.send_message(
                chat_id,
                "Maaf, saya hanya bisa memproses pesan teks untuk saat ini.",
                reply_to_message_id=message_id,
            )
            return

        if text.startswith("/"):
            await self._handle_command(chat_id, message_id, text)
            return

        await self._forward_to_devin(chat_id, message_id, text)

    async def _handle_command(self, chat_id: int, message_id: int | None, text: str) -> None:
        parts = text.split(maxsplit=1)
        command = parts[0].split("@", 1)[0].lower()
        argument = parts[1] if len(parts) > 1 else ""

        if command in ("/start", "/help"):
            await self._telegram.send_message(chat_id, HELP_TEXT, reply_to_message_id=message_id)
            return

        if command == "/new":
            prompt = argument.strip()
            if not prompt:
                await self._telegram.send_message(
                    chat_id,
                    "Cara pakai: /new <prompt awal untuk Devin>",
                    reply_to_message_id=message_id,
                )
                return
            await self._cancel_poll(chat_id)
            self._storage.clear_session(chat_id)
            await self._start_new_session(chat_id, message_id, prompt)
            return

        if command == "/status":
            session_id = self._storage.get_session(chat_id)
            if not session_id:
                await self._telegram.send_message(
                    chat_id,
                    "Belum ada sesi Devin di chat ini. Kirim pesan apa pun untuk memulai.",
                    reply_to_message_id=message_id,
                )
                return
            try:
                details = await self._devin.get_session(session_id)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed to fetch session status")
                await self._telegram.send_message(
                    chat_id,
                    f"Gagal mengambil status sesi: {exc}",
                    reply_to_message_id=message_id,
                )
                return
            await self._telegram.send_message(
                chat_id,
                self._format_status(details),
                reply_to_message_id=message_id,
            )
            return

        if command == "/end":
            await self._cancel_poll(chat_id)
            session_id = self._storage.get_session(chat_id)
            self._storage.clear_session(chat_id)
            if session_id:
                await self._telegram.send_message(
                    chat_id,
                    f"Sesi {session_id} dilepas dari chat ini. Sesi Devin tetap berjalan; "
                    "kirim pesan baru untuk memulai sesi berikutnya.",
                    reply_to_message_id=message_id,
                )
            else:
                await self._telegram.send_message(
                    chat_id,
                    "Tidak ada sesi aktif yang perlu dilepas.",
                    reply_to_message_id=message_id,
                )
            return

        await self._telegram.send_message(
            chat_id,
            f"Perintah {command} tidak dikenal. Kirim /help untuk daftar perintah.",
            reply_to_message_id=message_id,
        )

    async def _forward_to_devin(self, chat_id: int, message_id: int | None, text: str) -> None:
        session_id = self._storage.get_session(chat_id)
        if session_id is None:
            await self._start_new_session(chat_id, message_id, text)
            return
        try:
            await self._telegram.send_chat_action(chat_id, "typing")
            await self._devin.send_message(session_id, text)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to send message to Devin session %s", session_id)
            await self._telegram.send_message(
                chat_id,
                f"Gagal mengirim pesan ke Devin: {exc}",
                reply_to_message_id=message_id,
            )
            return
        await self._ensure_poll_task(chat_id, session_id)

    async def _start_new_session(self, chat_id: int, message_id: int | None, prompt: str) -> None:
        try:
            await self._telegram.send_chat_action(chat_id, "typing")
            created = await self._devin.create_session(
                prompt,
                title=f"Telegram chat {chat_id}",
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to create Devin session for chat %s", chat_id)
            await self._telegram.send_message(
                chat_id,
                f"Gagal membuat sesi Devin: {exc}",
                reply_to_message_id=message_id,
            )
            return
        self._storage.set_session(chat_id, created.session_id)
        # User's prompt itself is the first message inside the session, so we
        # mark a synthetic event_id for it to avoid echoing it back when we
        # poll. The real event_ids will be assigned by Devin.
        await self._telegram.send_message(
            chat_id,
            (
                f"Sesi Devin dibuat: {created.session_id}\n"
                f"Pantau di: {created.url}\n\n"
                "Saya akan kirim balasan Devin ke chat ini segera setelah ada."
            ),
            reply_to_message_id=message_id,
        )
        await self._ensure_poll_task(chat_id, created.session_id)

    # ------------------------------------------------------------------
    # Polling Devin for new replies
    # ------------------------------------------------------------------

    async def _ensure_poll_task(self, chat_id: int, session_id: str) -> None:
        async with self._poll_lock:
            existing = self._poll_tasks.get(chat_id)
            if existing and not existing.done():
                return
            task = asyncio.create_task(
                self._poll_session(chat_id, session_id),
                name=f"poll-{chat_id}-{session_id}",
            )
            self._poll_tasks[chat_id] = task

    async def _cancel_poll(self, chat_id: int) -> None:
        async with self._poll_lock:
            task = self._poll_tasks.pop(chat_id, None)
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _poll_session(self, chat_id: int, session_id: str) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._settings.poll_max_seconds
        interval = self._settings.poll_interval_seconds
        try:
            while loop.time() < deadline:
                try:
                    details = await self._devin.get_session(session_id)
                except Exception:  # noqa: BLE001
                    logger.exception("Polling error for session %s", session_id)
                    await asyncio.sleep(interval)
                    continue

                # Mark every existing event as seen on the first iteration so
                # we never re-deliver the user's own prompt or messages that
                # were processed in a previous run.
                new_messages = []
                for msg in details.messages:
                    if self._storage.mark_seen(session_id, msg.event_id):
                        new_messages.append(msg)

                for msg in new_messages:
                    if msg.type == "devin_message" and msg.message.strip():
                        await self._telegram.send_message(chat_id, msg.message)

                if details.status_enum in {"finished", "expired"}:
                    await self._telegram.send_message(
                        chat_id,
                        f"Sesi Devin {session_id} sekarang berstatus: {details.status_enum}.",
                    )
                    return

                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            logger.info("Poll task cancelled for chat %s session %s", chat_id, session_id)
            raise
        finally:
            async with self._poll_lock:
                if self._poll_tasks.get(chat_id) is asyncio.current_task():
                    self._poll_tasks.pop(chat_id, None)

    @staticmethod
    def _format_status(details: SessionDetails) -> str:
        return (
            f"Session ID: {details.session_id}\n"
            f"Status: {details.status_enum or details.status}\n"
            f"Total messages: {len(details.messages)}"
        )
