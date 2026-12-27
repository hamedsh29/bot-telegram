"""Durable notification enqueue/retry bookkeeping; does not send Telegram messages."""
from datetime import datetime, timedelta, timezone
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import NotificationOutbox


def stage_notification(session: AsyncSession, *, dedupe_key: str,
                      recipient_telegram_id: int, message_text: str,
                      due_at: datetime | None = None, max_attempts: int = 5) -> NotificationOutbox:
    """Add an outbox row to the caller's transaction without committing it.

    Use this inside a business workflow so the state change and its notification
    are committed (or rolled back) together. The unique dedupe constraint is the
    final guard against duplicate event keys.
    """
    if not dedupe_key.strip() or len(dedupe_key) > 180:
        raise ValueError("dedupe_key must contain 1 to 180 characters")
    if recipient_telegram_id <= 0 or not message_text.strip():
        raise ValueError("recipient and message are required")
    if max_attempts < 1 or max_attempts > 20:
        raise ValueError("max_attempts must be between 1 and 20")
    item = NotificationOutbox(
        dedupe_key=dedupe_key, recipient_telegram_id=recipient_telegram_id,
        message_text=message_text, status="pending", attempts=0,
        due_at=due_at or datetime.now(timezone.utc), max_attempts=max_attempts,
    )
    session.add(item)
    return item


async def enqueue_notification(session: AsyncSession, *, dedupe_key: str,
                               recipient_telegram_id: int, message_text: str,
                               due_at: datetime | None = None, max_attempts: int = 5) -> NotificationOutbox:
    if not dedupe_key.strip() or len(dedupe_key) > 180:
        raise ValueError("dedupe_key must contain 1 to 180 characters")
    if recipient_telegram_id <= 0 or not message_text.strip():
        raise ValueError("recipient and message are required")
    if max_attempts < 1 or max_attempts > 20:
        raise ValueError("max_attempts must be between 1 and 20")
    existing = await session.scalar(select(NotificationOutbox).where(
        NotificationOutbox.dedupe_key == dedupe_key
    ))
    if existing:
        return existing
    item = NotificationOutbox(dedupe_key=dedupe_key,
        recipient_telegram_id=recipient_telegram_id, message_text=message_text,
        due_at=due_at or datetime.now(timezone.utc), max_attempts=max_attempts)
    session.add(item)
    try:
        await session.commit()
        await session.refresh(item)
        return item
    except IntegrityError:
        # A concurrent request may have inserted the same idempotency key.
        await session.rollback()
        existing = await session.scalar(select(NotificationOutbox).where(
            NotificationOutbox.dedupe_key == dedupe_key
        ))
        if existing is None:
            raise
        return existing


async def list_due_notifications(session: AsyncSession, *, now: datetime | None = None,
                                 limit: int = 50) -> list[NotificationOutbox]:
    if limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500")
    current = now or datetime.now(timezone.utc)
    statement = (select(NotificationOutbox)
        .where(NotificationOutbox.status == "pending", NotificationOutbox.due_at <= current,
               NotificationOutbox.attempts < NotificationOutbox.max_attempts)
        .order_by(NotificationOutbox.due_at, NotificationOutbox.id)
        .limit(limit).with_for_update(skip_locked=True))
    return list((await session.scalars(statement)).all())


async def claim_due_notifications(session: AsyncSession, *, now: datetime | None = None,
                                  limit: int = 50, lease_seconds: int = 300) -> list[NotificationOutbox]:
    """Atomically lease due rows to one worker; expired leases become claimable again."""
    current = now or datetime.now(timezone.utc)
    if limit < 1 or limit > 500 or lease_seconds < 30 or lease_seconds > 3600:
        raise ValueError("invalid claim limit or lease duration")
    statement = (select(NotificationOutbox)
        .where(or_(
            and_(NotificationOutbox.status == "pending", NotificationOutbox.due_at <= current,
                 NotificationOutbox.attempts < NotificationOutbox.max_attempts),
            and_(NotificationOutbox.status == "processing", NotificationOutbox.lease_until <= current),
        ))
        .order_by(NotificationOutbox.due_at, NotificationOutbox.id)
        .limit(limit).with_for_update(skip_locked=True))
    items = list((await session.scalars(statement)).all())
    claimed = []
    for item in items:
        if item.attempts >= item.max_attempts:
            item.status = "failed"
            item.lease_until = None
            item.last_error = item.last_error or "Worker lease expired after final attempt"
            continue
        item.status = "processing"
        item.attempts += 1
        item.lease_until = current + timedelta(seconds=lease_seconds)
        claimed.append(item)
    if items:
        await session.commit()
    return claimed


async def mark_notification_sent(session: AsyncSession, item_id: int,
                                 sent_at: datetime | None = None) -> None:
    item = await session.get(NotificationOutbox, item_id)
    if item is None or item.status != "processing":
        raise ValueError("claimed notification not found")
    item.status = "sent"
    item.sent_at = sent_at or datetime.now(timezone.utc)
    item.last_error = None
    item.lease_until = None
    await session.commit()


async def mark_notification_failed(session: AsyncSession, item_id: int, error: str,
                                   *, retry_after_seconds: int = 300,
                                   failed_at: datetime | None = None) -> None:
    item = await session.get(NotificationOutbox, item_id)
    if item is None or item.status != "processing":
        raise ValueError("claimed notification not found")
    if retry_after_seconds < 0 or retry_after_seconds > 86400:
        raise ValueError("retry delay must be between 0 and 86400 seconds")
    item.last_error = error[:2000]
    item.lease_until = None
    if item.attempts >= item.max_attempts:
        item.status = "failed"
    else:
        item.status = "pending"
        item.due_at = (failed_at or datetime.now(timezone.utc)) + timedelta(seconds=retry_after_seconds)
    await session.commit()
