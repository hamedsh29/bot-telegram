import asyncio

import pytest
from sqlalchemy import create_engine, inspect

from app.db.base import Base
from app.db.models import ConversationState, NotificationOutbox
from app.services.conversation_state import _key, get_snapshot
from app.services.notification_outbox import (
    enqueue_notification, list_due_notifications, stage_notification,
)


def test_persistent_state_and_outbox_schema():
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        inspector = inspect(engine)
        assert {"conversation_states", "notification_outbox"} <= set(inspector.get_table_names())
        state_unique = inspector.get_unique_constraints("conversation_states")
        assert any(c["column_names"] == ["bot_id", "chat_id", "thread_id", "business_connection_id", "user_id", "destiny"] for c in state_unique)
        outbox_unique = inspector.get_unique_constraints("notification_outbox")
        assert any(c["column_names"] == ["dedupe_key"] for c in outbox_unique)
    finally:
        engine.dispose()


def test_conversation_key_validation_and_empty_snapshot():
    with pytest.raises(ValueError):
        _key("100", 200)

    class EmptySession:
        async def scalar(self, statement):
            return None

    result = asyncio.run(get_snapshot(EmptySession(), 100, 200))
    assert result == {"state": None, "data": {}}


def test_notification_validation_and_due_query_compile():
    class EmptySession:
        async def scalar(self, statement):
            return None

    async def run():
        with pytest.raises(ValueError):
            await enqueue_notification(EmptySession(), dedupe_key="", recipient_telegram_id=1,
                                       message_text="hello")
        with pytest.raises(ValueError):
            await enqueue_notification(EmptySession(), dedupe_key="x", recipient_telegram_id=0,
                                       message_text="hello")
        with pytest.raises(ValueError):
            await list_due_notifications(EmptySession(), limit=0)
    asyncio.run(run())

    assert NotificationOutbox.__tablename__ == "notification_outbox"
    assert ConversationState.__tablename__ == "conversation_states"


def test_stage_notification_joins_caller_transaction_without_commit():
    class StagingSession:
        def __init__(self):
            self.added = []
            self.committed = False

        def add(self, item):
            self.added.append(item)

        async def commit(self):
            self.committed = True

    session = StagingSession()
    item = stage_notification(
        session, dedupe_key="enrollment:42:confirmed",
        recipient_telegram_id=12345, message_text="ثبت‌نام تأیید شد",
    )
    assert item in session.added
    assert item.status == "pending"
    assert item.recipient_telegram_id == 12345
    assert session.committed is False

    with pytest.raises(ValueError):
        stage_notification(session, dedupe_key="x", recipient_telegram_id=0, message_text="test")
