"""SQLAlchemy-backed aiogram FSM storage.

The storage persists state and FSM data across process restarts. It deliberately
uses the existing application database engine and does not require Redis.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StorageKey
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.db.models import ConversationState
from app.db.session import SessionFactory


class SQLAlchemyFSMStorage(BaseStorage):
    """Persist aiogram FSM snapshots in ``conversation_states``."""

    @staticmethod
    def _scope(key: StorageKey) -> dict[str, Any]:
        return {
            "bot_id": int(key.bot_id),
            "chat_id": int(key.chat_id),
            "thread_id": int(key.thread_id) if key.thread_id is not None else 0,
            "business_connection_id": key.business_connection_id or "",
            "user_id": int(key.user_id),
            "destiny": key.destiny or "default",
        }

    @staticmethod
    def _normalize_state(state: str | State | None) -> str | None:
        if isinstance(state, State):
            return state.state
        return state

    async def _read_or_create(self, key: StorageKey) -> ConversationState:
        scope = self._scope(key)
        async with SessionFactory() as session:
            row = await session.scalar(
                select(ConversationState).where(*[
                    getattr(ConversationState, name) == value
                    for name, value in scope.items()
                ])
            )
            if row is not None:
                # Return a detached snapshot; callers only read its scalar fields.
                await session.commit()
                return row
            row = ConversationState(**scope, state=None, data_json={})
            session.add(row)
            try:
                await session.commit()
                await session.refresh(row)
                return row
            except IntegrityError:
                await session.rollback()
                row = await session.scalar(
                    select(ConversationState).where(*[
                        getattr(ConversationState, name) == value
                        for name, value in scope.items()
                    ])
                )
                if row is None:
                    raise
                await session.commit()
                return row

    async def set_state(self, key: StorageKey, state: str | State | None = None) -> None:
        value = self._normalize_state(state)
        scope = self._scope(key)
        async with SessionFactory() as session:
            result = await session.execute(
                select(ConversationState).where(*[
                    getattr(ConversationState, name) == item
                    for name, item in scope.items()
                ]).with_for_update()
            )
            row = result.scalar_one_or_none()
            if row is None:
                row = ConversationState(**scope, state=value, data_json={})
                session.add(row)
            else:
                row.state = value
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                await session.execute(
                    update(ConversationState)
                    .where(*[
                        getattr(ConversationState, name) == item
                        for name, item in scope.items()
                    ]).values(state=value)
                )
                await session.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        row = await self._read_or_create(key)
        return row.state

    async def set_data(self, key: StorageKey, data: Mapping[str, Any]) -> None:
        if not isinstance(data, Mapping):
            raise TypeError(f"FSM data must be mapping-like, got {type(data).__name__}")
        copied = dict(data)
        # Fail early with a clear message instead of persisting unserializable objects.
        json.dumps(copied, ensure_ascii=False)
        scope = self._scope(key)
        async with SessionFactory() as session:
            result = await session.execute(
                select(ConversationState).where(*[
                    getattr(ConversationState, name) == item
                    for name, item in scope.items()
                ]).with_for_update()
            )
            row = result.scalar_one_or_none()
            if row is None:
                row = ConversationState(**scope, state=None, data_json=copied)
                session.add(row)
            else:
                row.data_json = copied
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                await session.execute(
                    update(ConversationState)
                    .where(*[
                        getattr(ConversationState, name) == item
                        for name, item in scope.items()
                    ]).values(data_json=copied)
                )
                await session.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        row = await self._read_or_create(key)
        return dict(row.data_json or {})

    async def update_data(self, key: StorageKey, data: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise TypeError(f"FSM data must be mapping-like, got {type(data).__name__}")
        scope = self._scope(key)
        async with SessionFactory() as session:
            result = await session.execute(
                select(ConversationState).where(*[
                    getattr(ConversationState, name) == item
                    for name, item in scope.items()
                ]).with_for_update()
            )
            row = result.scalar_one_or_none()
            if row is None:
                merged = dict(data)
                json.dumps(merged, ensure_ascii=False)
                row = ConversationState(**scope, state=None, data_json=merged)
                session.add(row)
            else:
                merged = dict(row.data_json or {})
                merged.update(data)
                json.dumps(merged, ensure_ascii=False)
                row.data_json = merged
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                # A competing first write won the unique-key race; retry under row lock.
                async with SessionFactory() as retry_session:
                    result = await retry_session.execute(
                        select(ConversationState).where(*[
                            getattr(ConversationState, name) == item
                            for name, item in scope.items()
                        ]).with_for_update()
                    )
                    row = result.scalar_one()
                    merged = dict(row.data_json or {})
                    merged.update(data)
                    json.dumps(merged, ensure_ascii=False)
                    row.data_json = merged
                    await retry_session.commit()
            return merged.copy()

    async def close(self) -> None:
        """The shared application engine is owned and closed by app.main."""
        return None

    async def clear(self, key: StorageKey) -> None:
        """Remove the complete state snapshot for a key."""
        scope = self._scope(key)
        async with SessionFactory() as session:
            await session.execute(delete(ConversationState).where(*[
                getattr(ConversationState, name) == item
                for name, item in scope.items()
            ]))
            await session.commit()
