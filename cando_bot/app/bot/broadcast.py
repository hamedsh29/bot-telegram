"""Admin-only broadcast tools for registered Telegram chats and bot users."""
from __future__ import annotations

import asyncio
import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import text

from app.config import settings
from app.db.session import SessionFactory

router = Router()
logger = logging.getLogger(__name__)


class BroadcastStates(StatesGroup):
    message = State()
    confirm = State()


async def _is_admin(telegram_id: int) -> bool:
    if telegram_id in settings.admin_ids:
        return True
    async with SessionFactory() as session:
        return bool(await session.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM users WHERE telegram_id=:tid AND is_admin=true AND status='active')"
        ), {"tid": telegram_id}))


def _audience_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 همه مخاطبان فعال بات", callback_data="broadcast:users")],
        [InlineKeyboardButton(text="📢 همه کانال‌های ثبت‌شده", callback_data="broadcast:channels")],
        [InlineKeyboardButton(text="👥 همه گروه‌های ثبت‌شده", callback_data="broadcast:groups")],
        [InlineKeyboardButton(text="📣 همه کانال‌ها و گروه‌ها", callback_data="broadcast:chats")],
        [InlineKeyboardButton(text="لغو", callback_data="broadcast:cancel")],
    ])


@router.callback_query(F.data == "admin_dashboard:broadcast")
async def open_broadcast_menu(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    await state.clear()
    if callback.message:
        await callback.message.answer(
            "ارسال پیام گروهی\n\n"
            "برای ثبت کانال یا گروه، بات را در آن عضو/مدیر کنید و دستور /cando_register را همان‌جا اجرا کنید. "
            "ارسال فقط به مقصدهایی انجام می‌شود که ثبت و دسترسی بات در آن‌ها تأیید شده باشد.",
            reply_markup=_audience_keyboard(),
        )
    await callback.answer()


@router.message(F.text == "/cando_register")
async def register_broadcast_chat(message: Message) -> None:
    if message.chat.type not in {"group", "supergroup", "channel"}:
        await message.answer("این دستور را داخل همان کانال یا گروه اجرا کنید.")
        return
    # Channel posts have no user sender; the post itself is a channel-admin action.
    if message.chat.type == "channel":
        if not message.sender_chat or message.sender_chat.id != message.chat.id:
            return
        actor_id = None
    else:
        if not message.from_user or not await _is_admin(message.from_user.id):
            await message.reply("ثبت مقصد فقط توسط مدیر بات مجاز است.")
            return
        actor_id = message.from_user.id
    try:
        bot_member = await message.bot.get_chat_member(message.chat.id, (await message.bot.get_me()).id)
        if bot_member.status not in {"administrator", "creator"}:
            await message.reply("ابتدا بات را در این مقصد مدیر کنید و مجوز ارسال پیام بدهید.")
            return
        if message.chat.type == "channel" and not getattr(bot_member, "can_post_messages", False):
            await message.reply("بات در این کانال مجوز ارسال پست ندارد.")
            return
        chat = await message.bot.get_chat(message.chat.id)
        kind = "channel" if message.chat.type == "channel" else "group"
        async with SessionFactory() as session:
            await session.execute(text("""
                INSERT INTO broadcast_targets (chat_id, title, chat_type, added_by_telegram_id, is_active)
                VALUES (:chat_id, :title, :chat_type, :actor, true)
                ON CONFLICT (chat_id) DO UPDATE SET title=EXCLUDED.title,
                    chat_type=EXCLUDED.chat_type, is_active=true, updated_at=now()
            """), {
                "chat_id": chat.id, "title": chat.title or str(chat.id),
                "chat_type": kind, "actor": actor_id,
            })
            await session.commit()
        await message.reply(f"این {('کانال' if kind == 'channel' else 'گروه')} برای ارسال‌های مدیریتی ثبت شد.")
    except Exception:
        logger.exception("Could not register broadcast destination")
        await message.reply("ثبت مقصد انجام نشد؛ دسترسی بات و وضعیت پایگاه داده بررسی شود.")


@router.callback_query(F.data.in_({"broadcast:users", "broadcast:channels", "broadcast:groups", "broadcast:chats", "broadcast:cancel"}))
async def choose_broadcast_audience(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    choice = (callback.data or "").split(":", 1)[1]
    if choice == "cancel":
        await state.clear()
        if callback.message:
            await callback.message.edit_text("ارسال لغو شد.")
        await callback.answer()
        return
    if choice not in {"users", "channels", "groups", "chats"}:
        await callback.answer("گزینه نامعتبر است.", show_alert=True)
        return
    async with SessionFactory() as session:
        if choice == "users":
            count = int(await session.scalar(text(
                "SELECT count(*) FROM users WHERE status='active' AND telegram_id IS NOT NULL"
            )) or 0)
        else:
            kinds = ["channel"] if choice == "channels" else ["group"] if choice == "groups" else ["channel", "group"]
            count = int(await session.scalar(text(
                "SELECT count(*) FROM broadcast_targets WHERE is_active=true AND chat_type = ANY(:kinds)"
            ), {"kinds": kinds}) or 0)
    if count == 0:
        await callback.answer("برای این گروه مقصدی ثبت نشده است.", show_alert=True)
        return
    await state.update_data(audience=choice, target_count=count)
    await state.set_state(BroadcastStates.message)
    if callback.message:
        await callback.message.answer(
            f"تعداد مقصدها: {count}\nاکنون متن پیام را در یک پیام جداگانه ارسال کنید. برای لغو /cancel"
        )
    await callback.answer()


@router.message(BroadcastStates.message, F.text)
async def receive_broadcast_text(message: Message, state: FSMContext) -> None:
    if not await _is_admin(message.from_user.id):
        await state.clear()
        return
    if message.text == "/cancel":
        await state.clear()
        await message.answer("ارسال لغو شد.")
        return
    body = message.text.strip()
    if not body or len(body) > 4096:
        await message.answer("متن باید بین ۱ تا ۴۰۹۶ نویسه باشد.")
        return
    data = await state.get_data()
    await state.update_data(body=body)
    await state.set_state(BroadcastStates.confirm)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ تأیید و ارسال", callback_data="broadcast:send"),
        InlineKeyboardButton(text="❌ انصراف", callback_data="broadcast:cancel"),
    ]])
    await message.answer(
        f"پیش‌نمایش پیام برای {data.get('target_count', 0)} مقصد:\n\n{body}\n\n"
        "با تأیید، پیام برای تمام مقصدهای انتخاب‌شده ارسال می‌شود.",
        reply_markup=kb,
    )


@router.callback_query(F.data == "broadcast:send", BroadcastStates.confirm)
async def confirm_broadcast(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    data = await state.get_data()
    audience, body = data.get("audience"), data.get("body")
    if audience not in {"users", "channels", "groups", "chats"} or not body:
        await state.clear()
        await callback.answer("اطلاعات ارسال معتبر نیست؛ دوباره شروع کنید.", show_alert=True)
        return
    async with SessionFactory() as session:
        if audience == "users":
            destinations = list((await session.scalars(text(
                "SELECT telegram_id FROM users WHERE status='active' AND telegram_id IS NOT NULL ORDER BY id"
            ))).all())
        else:
            kinds = ["channel"] if audience == "channels" else ["group"] if audience == "groups" else ["channel", "group"]
            destinations = list((await session.scalars(text(
                "SELECT chat_id FROM broadcast_targets WHERE is_active=true AND chat_type = ANY(:kinds) ORDER BY title"
            ), {"kinds": kinds})).all())
        await session.execute(text("""
            INSERT INTO audit_logs (actor_user_id, action, entity_type, entity_id, details_json)
            SELECT id, 'broadcast_started', 'broadcast', NULL,
                   jsonb_build_object('audience', :audience, 'target_count', :count)
            FROM users WHERE telegram_id=:telegram_id
        """), {"audience": audience, "count": len(destinations), "telegram_id": callback.from_user.id})
        await session.commit()
    await state.clear()
    await callback.answer("ارسال آغاز شد.")
    if callback.message:
        await callback.message.answer(f"ارسال به {len(destinations)} مقصد آغاز شد؛ نتیجه پس از پایان اعلام می‌شود.")
    sent = failed = 0
    bot = callback.bot
    for chat_id in destinations:
        try:
            await bot.send_message(chat_id=int(chat_id), text=body)
            sent += 1
        except Exception as exc:
            failed += 1
            logger.warning("Broadcast delivery failed for destination %s: %s", chat_id, type(exc).__name__)
            retry_after = getattr(exc, "retry_after", None)
            if retry_after:
                await asyncio.sleep(min(30, max(1, int(float(retry_after)) + 1)))
        await asyncio.sleep(0.05)
    if callback.message:
        await callback.message.answer(
            f"گزارش ارسال:\nموفق: {sent}\nناموفق: {failed}\nکل مقصدها: {len(destinations)}"
        )
