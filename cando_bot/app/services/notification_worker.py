"""Single-process polling worker for the durable Telegram notification outbox.

Delivery is at-least-once: a process crash after Telegram accepts a message but
before the database marks it sent can cause a retry after the lease expires.
"""
from __future__ import annotations

import asyncio
import logging

from app.db.session import SessionFactory
from app.services.notification_outbox import (
    claim_due_notifications,
    mark_notification_failed,
    mark_notification_sent,
)

logger = logging.getLogger(__name__)


async def deliver_notification_batch(bot, *, limit: int = 30) -> int:
    """Claim and attempt one batch. Returns the number of claimed notifications."""
    async with SessionFactory() as session:
        items = await claim_due_notifications(session, limit=limit, lease_seconds=300)

    for item in items:
        try:
            await bot.send_message(chat_id=item.recipient_telegram_id, text=item.message_text)
        except Exception as exc:  # Telegram/network errors must not stop the worker loop.
            # Telegram's flood-control response carries a server-specified retry_after.
            # Respect it (with a small safety margin); otherwise use exponential backoff.
            retry_after = getattr(exc, "retry_after", None)
            if retry_after is not None:
                delay = min(86400, max(1, int(float(retry_after)) + 2))
            else:
                delay = min(3600, 30 * (2 ** max(0, item.attempts - 1)))
            async with SessionFactory() as session:
                await mark_notification_failed(
                    session, item.id, f"{type(exc).__name__}: {exc}",
                    retry_after_seconds=delay,
                )
            logger.warning("Notification %s failed; retry delay=%ss", item.id, delay)
        else:
            async with SessionFactory() as session:
                await mark_notification_sent(session, item.id)
    return len(items)


async def notification_worker_loop(bot, *, poll_interval: float = 5.0) -> None:
    """Run until cancelled; database outages are logged and retried next cycle."""
    if poll_interval < 1 or poll_interval > 300:
        raise ValueError("poll_interval must be between 1 and 300 seconds")
    while True:
        try:
            await deliver_notification_batch(bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Notification worker cycle failed")
        await asyncio.sleep(poll_interval)
