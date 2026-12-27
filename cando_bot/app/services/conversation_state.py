"""Database-backed conversation snapshots; adapter wiring is intentionally separate."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConversationState


def _key(chat_id: int, user_id: int) -> tuple[int, int]:
    if not isinstance(chat_id, int) or not isinstance(user_id, int):
        raise ValueError("chat_id and user_id must be integers")
    return chat_id, user_id


async def get_snapshot(session: AsyncSession, chat_id: int, user_id: int) -> dict:
    chat_id, user_id = _key(chat_id, user_id)
    row = await session.scalar(select(ConversationState).where(
        ConversationState.bot_id == 0, ConversationState.chat_id == chat_id,
        ConversationState.thread_id == 0, ConversationState.business_connection_id == "",
        ConversationState.user_id == user_id, ConversationState.destiny == "default"
    ))
    return {"state": row.state, "data": dict(row.data_json or {})} if row else {"state": None, "data": {}}


async def save_snapshot(session: AsyncSession, chat_id: int, user_id: int,
                        state: str | None, data: dict | None = None) -> ConversationState:
    chat_id, user_id = _key(chat_id, user_id)
    if data is not None and not isinstance(data, dict):
        raise ValueError("FSM data must be a dictionary")
    row = await session.scalar(select(ConversationState).where(
        ConversationState.bot_id == 0, ConversationState.chat_id == chat_id,
        ConversationState.thread_id == 0, ConversationState.business_connection_id == "",
        ConversationState.user_id == user_id, ConversationState.destiny == "default"
    ).with_for_update())
    if row is None:
        row = ConversationState(bot_id=0, chat_id=chat_id, thread_id=0, business_connection_id="",
                                 user_id=user_id, destiny="default", state=state, data_json=data or {})
        session.add(row)
    else:
        row.state = state
        if data is not None:
            row.data_json = data
    await session.commit()
    await session.refresh(row)
    return row


async def update_snapshot_data(session: AsyncSession, chat_id: int, user_id: int,
                               updates: dict) -> dict:
    if not isinstance(updates, dict):
        raise ValueError("FSM updates must be a dictionary")
    snapshot = await get_snapshot(session, chat_id, user_id)
    snapshot["data"].update(updates)
    await save_snapshot(session, chat_id, user_id, snapshot["state"], snapshot["data"])
    return snapshot["data"]


async def clear_snapshot(session: AsyncSession, chat_id: int, user_id: int) -> None:
    chat_id, user_id = _key(chat_id, user_id)
    row = await session.scalar(select(ConversationState).where(
        ConversationState.bot_id == 0, ConversationState.chat_id == chat_id,
        ConversationState.thread_id == 0, ConversationState.business_connection_id == "",
        ConversationState.user_id == user_id, ConversationState.destiny == "default"
    ))
    if row is not None:
        await session.delete(row)
        await session.commit()
