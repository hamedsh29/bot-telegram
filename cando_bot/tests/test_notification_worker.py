import asyncio
import sys
import types
from types import SimpleNamespace

# The test exercises the worker orchestration, not PostgreSQL driver loading.
_session_stub = types.ModuleType("app.db.session")
_session_stub.SessionFactory = None
sys.modules["app.db.session"] = _session_stub

from app.services import notification_worker as worker


class _SessionContext:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _Bot:
    def __init__(self, error=None):
        self.error = error
        self.sent = []

    async def send_message(self, *, chat_id, text):
        self.sent.append((chat_id, text))
        if self.error:
            raise self.error


def test_deliver_notification_batch_marks_success(monkeypatch):
    item = SimpleNamespace(id=7, recipient_telegram_id=9001, message_text="hello", attempts=1)
    marked = []

    async def claim(session, **kwargs):
        return [item]

    async def mark_sent(session, item_id):
        marked.append(item_id)

    async def mark_failed(*args, **kwargs):
        raise AssertionError("failure path must not run")

    monkeypatch.setattr(worker, "SessionFactory", _SessionContext)
    monkeypatch.setattr(worker, "claim_due_notifications", claim)
    monkeypatch.setattr(worker, "mark_notification_sent", mark_sent)
    monkeypatch.setattr(worker, "mark_notification_failed", mark_failed)
    bot = _Bot()

    count = asyncio.run(worker.deliver_notification_batch(bot))
    assert count == 1
    assert bot.sent == [(9001, "hello")]
    assert marked == [7]


def test_deliver_notification_batch_respects_telegram_retry_after(monkeypatch):
    item = SimpleNamespace(id=8, recipient_telegram_id=9002, message_text="hello", attempts=2)
    recorded = []

    class FloodWait(Exception):
        retry_after = 47

    async def claim(session, **kwargs):
        return [item]

    async def mark_sent(*args, **kwargs):
        raise AssertionError("success path must not run")

    async def mark_failed(session, item_id, error, *, retry_after_seconds):
        recorded.append((item_id, retry_after_seconds, error))

    monkeypatch.setattr(worker, "SessionFactory", _SessionContext)
    monkeypatch.setattr(worker, "claim_due_notifications", claim)
    monkeypatch.setattr(worker, "mark_notification_sent", mark_sent)
    monkeypatch.setattr(worker, "mark_notification_failed", mark_failed)
    bot = _Bot(error=FloodWait("too many requests"))

    count = asyncio.run(worker.deliver_notification_batch(bot))
    assert count == 1
    assert recorded[0][0:2] == (8, 49)
