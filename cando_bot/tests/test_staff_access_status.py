from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.bot import handlers


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["admin", "support"])
async def test_inactive_staff_account_is_denied(monkeypatch, role):
    user = SimpleNamespace(
        status="blocked",
        is_admin=(role == "admin"),
        is_support=(role == "support"),
    )
    result = AsyncMock(return_value=user)
    session = AsyncMock()
    session.scalar = result

    class SessionContext:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(handlers, "SessionFactory", lambda: SessionContext())
    if role == "admin":
        access = await handlers._admin_user(123456)
    else:
        access = await handlers._support_user(123456)

    assert access is None
    session.commit.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["admin", "support"])
async def test_active_staff_account_keeps_existing_access(monkeypatch, role):
    user = SimpleNamespace(
        status="active",
        is_admin=(role == "admin"),
        is_support=(role == "support"),
    )
    session = AsyncMock()
    session.scalar = AsyncMock(return_value=user)

    class SessionContext:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(handlers, "SessionFactory", lambda: SessionContext())
    if role == "admin":
        access = await handlers._admin_user(123456)
    else:
        access = await handlers._support_user(123456)

    assert access is user
