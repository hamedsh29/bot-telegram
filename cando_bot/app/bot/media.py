"""Admin-managed Telegram media library and learner access delivery."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import text

from app.config import settings
from app.db.session import SessionFactory

router = Router()
logger = logging.getLogger(__name__)


class MediaUploadStates(StatesGroup):
    waiting_for_file = State()
    waiting_for_metadata = State()


async def _is_admin(telegram_id: int) -> bool:
    # Configured admin IDs are a bootstrap grant, not a bypass for blocked users.
    async with SessionFactory() as session:
        return bool(await session.scalar(text(
            """
            SELECT EXISTS (
                SELECT 1 FROM users
                WHERE telegram_id=:tid AND status='active'
                  AND (is_admin=true OR :configured_admin=true)
            )
            """
        ), {"tid": telegram_id, "configured_admin": telegram_id in settings.admin_ids}))


def _extract_media(message: Message):
    if message.photo:
        item = message.photo[-1]
        return ("photo", item.file_id, item.file_unique_id, None, item.file_size, None)
    for attr, kind in (
        ("video", "video"), ("audio", "audio"), ("document", "document"),
        ("voice", "voice"), ("video_note", "video_note"),
    ):
        item = getattr(message, attr, None)
        if item:
            return (
                kind, item.file_id, item.file_unique_id,
                getattr(item, "mime_type", None), getattr(item, "file_size", None),
                getattr(item, "duration", None),
            )
    return None


@router.message(Command("media_add"))
async def begin_media_upload(message: Message, state: FSMContext) -> None:
    if not message.from_user or not await _is_admin(message.from_user.id):
        await message.answer("این عملیات فقط برای مدیران مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) < 3 or parts[1] not in {"course", "product"} or not parts[2].isdigit():
        await message.answer(
            "روش استفاده:\n/media_add course شناسه_دوره [sample|cover|gallery|promo|lesson] [public|enrolled|paid]\n"
            "/media_add product شناسه_محصول [sample|cover|gallery|promo|lesson] [public|enrolled|paid]"
        )
        return
    target, target_id = parts[1], int(parts[2])
    purpose = parts[3] if len(parts) > 3 else "sample"
    access = parts[4] if len(parts) > 4 else "public"
    if purpose not in {"cover", "gallery", "promo", "sample", "lesson"} or access not in {"public", "enrolled", "paid"}:
        await message.answer("نوع رسانه یا سطح دسترسی معتبر نیست.")
        return
    table, key = ("course_offerings", "course_offering_id") if target == "course" else ("learning_products", "learning_product_id")
    async with SessionFactory() as session:
        exists = await session.scalar(text(f"SELECT EXISTS(SELECT 1 FROM {table} WHERE id=:id AND is_active=true)"), {"id": target_id})
    if not exists:
        await message.answer("دوره یا محصول فعال با این شناسه پیدا نشد.")
        return
    await state.set_state(MediaUploadStates.waiting_for_file)
    await state.update_data(target=target, target_id=target_id, purpose=purpose, access=access)
    await message.answer("اکنون عکس، ویدئو، فایل صوتی، پیام صوتی یا سند را ارسال کنید. عنوان/شرح را می‌توانید در کپشن بنویسید. لغو: /cancel")


@router.message(MediaUploadStates.waiting_for_file, Command("cancel"))
async def cancel_media_upload(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("بارگذاری رسانه لغو شد.")


@router.message(MediaUploadStates.waiting_for_file)
async def receive_media_upload(message: Message, state: FSMContext) -> None:
    if not message.from_user or not await _is_admin(message.from_user.id):
        await state.clear()
        return
    item = _extract_media(message)
    if not item:
        await message.answer("فقط عکس، ویدئو، صوت، پیام صوتی یا سند قابل ثبت است.")
        return
    data = await state.get_data()
    kind, file_id, unique_id, mime, size, duration = item
    table = "course_media_assets" if data["target"] == "course" else "product_media_assets"
    fk = "course_offering_id" if data["target"] == "course" else "learning_product_id"
    caption = (message.caption or "").strip() or None
    title = caption[:250] if caption else None
    try:
        async with SessionFactory() as session:
            asset_id = await session.scalar(text("""
                INSERT INTO media_assets
                    (telegram_file_id, telegram_file_unique_id, media_type, title, caption,
                     mime_type, file_size, duration_seconds, created_by_telegram_id)
                VALUES (:file_id, :unique_id, :kind, :title, :caption, :mime, :size, :duration, :actor)
                RETURNING id
            """), {
                "file_id": file_id, "unique_id": unique_id, "kind": kind, "title": title,
                "caption": caption, "mime": mime, "size": size, "duration": duration,
                "actor": message.from_user.id,
            })
            await session.execute(text(f"""
                INSERT INTO {table}
                    ({fk}, media_asset_id, purpose, access_level, display_order)
                VALUES (:target_id, :asset_id, :purpose, :access,
                    COALESCE((SELECT MAX(display_order)+1 FROM {table} WHERE {fk}=:target_id), 0))
            """), {
                "target_id": data["target_id"], "asset_id": asset_id,
                "purpose": data["purpose"], "access": data["access"],
            })
            await session.commit()
        count = int(data.get("uploaded_count", 0)) + 1
        await state.update_data(uploaded_count=count)
        await message.answer(
            f"رسانه با موفقیت ثبت شد. شناسه رسانه: {asset_id}\n"
            f"نوع: {kind} | کاربرد: {data['purpose']} | دسترسی: {data['access']}\n"
            f"تعداد ثبت‌شده در این نوبت: {count}\n"
            "می‌توانید فایل بعدی را ارسال کنید یا ثبت را پایان دهید.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ اتمام ثبت فایل‌ها", callback_data="media:finish")],
                [InlineKeyboardButton(text="لغو بارگذاری", callback_data="media:cancel")],
            ]),
        )
    except Exception:
        logger.exception("Media asset save failed")
        await message.answer("ثبت رسانه انجام نشد؛ خطا ثبت شد و فایل اصلی در تلگرام باقی مانده است.")


async def _send_asset(bot, chat_id: int, row) -> None:
    method = {
        "photo": "send_photo", "video": "send_video", "audio": "send_audio",
        "document": "send_document", "voice": "send_voice", "video_note": "send_video_note",
    }[row["media_type"]]
    kwargs = {"chat_id": chat_id, "caption": row["caption"] or row["title"] or None}
    if method == "send_video_note":
        kwargs.pop("caption")
    kwargs[{"send_photo": "photo", "send_video": "video", "send_audio": "audio",
            "send_document": "document", "send_voice": "voice",
            "send_video_note": "video_note"}[method]] = row["telegram_file_id"]
    await getattr(bot, method)(**kwargs)


async def _send_public_media(message: Message, target: str, target_id: int) -> None:
    table, fk, target_table = (
        ("course_media_assets", "course_offering_id", "course_offerings")
        if target == "course" else ("product_media_assets", "learning_product_id", "learning_products")
    )
    async with SessionFactory() as session:
        title = await session.scalar(text(f"SELECT title FROM {target_table} WHERE id=:id AND is_active=true"), {"id": target_id})
        rows = (await session.execute(text(f"""
            SELECT a.media_type, a.telegram_file_id, a.title, a.caption
            FROM {table} m JOIN media_assets a ON a.id=m.media_asset_id
            WHERE m.{fk}=:id AND m.is_active=true AND a.is_active=true
              AND m.access_level='public'
            ORDER BY m.display_order, m.id
        """), {"id": target_id})).mappings().all()
    if title is None:
        await message.answer("مورد فعال پیدا نشد.")
        return
    if not rows:
        await message.answer(f"برای «{title}» هنوز محتوای نمونه عمومی ثبت نشده است.")
        return
    await message.answer(f"نمونه‌های عمومی: {title}")
    for row in rows:
        try:
            await _send_asset(message.bot, message.chat.id, row)
        except Exception as exc:
            logger.warning("Public media delivery failed: %s", type(exc).__name__)
            await message.answer("ارسال یکی از فایل‌ها ناموفق بود؛ مدیر باید شناسه رسانه را بررسی کند.")


@router.message(Command("course_media"))
async def course_media(message: Message) -> None:
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("روش استفاده: /course_media شناسه_دوره")
        return
    await _send_public_media(message, "course", int(parts[1]))


@router.message(Command("product_media"))
async def product_media(message: Message) -> None:
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("روش استفاده: /product_media شناسه_محصول")
        return
    await _send_public_media(message, "product", int(parts[1]))


@router.message(Command("media_list"))
async def list_media(message: Message) -> None:
    if not message.from_user or not await _is_admin(message.from_user.id):
        await message.answer("این عملیات فقط برای مدیران مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or parts[1] not in {"course", "product"} or not parts[2].isdigit():
        await message.answer("روش استفاده: /media_list course|product شناسه")
        return
    table, fk = ("course_media_assets", "course_offering_id") if parts[1] == "course" else ("product_media_assets", "learning_product_id")
    async with SessionFactory() as session:
        rows = (await session.execute(text(f"""
            SELECT m.id, a.media_type, a.title, m.purpose, m.access_level, m.is_active
            FROM {table} m JOIN media_assets a ON a.id=m.media_asset_id
            WHERE m.{fk}=:id ORDER BY m.display_order, m.id
        """), {"id": int(parts[2])})).all()
    if not rows:
        await message.answer("رسانه‌ای برای این مورد ثبت نشده است.")
        return
    lines = ["فهرست رسانه‌ها (برای غیرفعال‌سازی: /media_off شناسه_اتصال):"]
    lines.extend(f"#{r.id} | {r.media_type} | {r.title or 'بدون عنوان'} | {r.purpose} | {r.access_level} | {'فعال' if r.is_active else 'غیرفعال'}" for r in rows)
    await message.answer("\n".join(lines))


@router.message(Command("media_off"))
async def deactivate_media(message: Message) -> None:
    if not message.from_user or not await _is_admin(message.from_user.id):
        await message.answer("این عملیات فقط برای مدیران مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or parts[1] not in {"course", "product"} or not parts[2].isdigit():
        await message.answer("روش استفاده: /media_off course|product شناسه_اتصال")
        return
    table = "course_media_assets" if parts[1] == "course" else "product_media_assets"
    async with SessionFactory() as session:
        result = await session.execute(text(f"UPDATE {table} SET is_active=false WHERE id=:id"), {"id": int(parts[2])})
        await session.commit()
    if result.rowcount:
        await message.answer("اتصال رسانه غیرفعال شد؛ سابقه و فایل اصلی حذف نشد.")
    else:
        await message.answer("شناسه اتصال رسانه پیدا نشد.")


@router.message(Command("my_learning"))
async def my_learning(message: Message) -> None:
    if not message.from_user:
        return
    async with SessionFactory() as session:
        user_id = await session.scalar(text("SELECT id FROM users WHERE telegram_id=:tid AND status='active'"), {"tid": message.from_user.id})
        if not user_id:
            await message.answer("ابتدا /start را اجرا کنید.")
            return
        course_rows = (await session.execute(text("""
            SELECT DISTINCT a.media_type, a.telegram_file_id, a.title, a.caption
            FROM enrollments e
            JOIN student_profiles sp ON sp.id=e.student_id
            JOIN course_media_assets m ON m.course_offering_id=e.course_offering_id
            JOIN media_assets a ON a.id=m.media_asset_id
            WHERE sp.user_id=:uid AND e.status IN ('confirmed','completed')
              AND m.is_active=true AND a.is_active=true
              AND (
                m.access_level='public'
                OR (m.access_level='enrolled')
                OR (m.access_level='paid' AND EXISTS (
                    SELECT 1 FROM invoices i
                    JOIN payments p ON p.invoice_id=i.id AND p.status='verified'
                    WHERE i.enrollment_id=e.id
                    GROUP BY i.id, i.amount_irr
                    HAVING SUM(p.amount_irr) >= i.amount_irr
                ))
              )
            ORDER BY a.id
        """), {"uid": user_id})).mappings().all()
        product_rows = (await session.execute(text("""
            SELECT DISTINCT a.media_type, a.telegram_file_id, a.title, a.caption
            FROM product_orders o
            JOIN product_order_items oi ON oi.order_id=o.id
            JOIN product_media_assets m ON m.learning_product_id=oi.learning_product_id
            JOIN media_assets a ON a.id=m.media_asset_id
            WHERE o.user_id=:uid AND o.status IN ('paid','fulfilled')
              AND m.is_active=true AND a.is_active=true
              AND m.access_level IN ('public','enrolled','paid')
            ORDER BY a.id
        """), {"uid": user_id})).mappings().all()
    rows = list(course_rows) + list(product_rows)
    if not rows:
        await message.answer("هنوز محتوای اختصاصی قابل دسترسی برای شما ثبت نشده است.")
        return
    await message.answer(f"محتوای آموزشی قابل دسترسی شما: {len(rows)} فایل")
    for row in rows:
        try:
            await _send_asset(message.bot, message.chat.id, row)
        except Exception as exc:
            logger.warning("Learner media delivery failed: %s", type(exc).__name__)
            await message.answer("ارسال یک فایل ناموفق بود؛ لطفاً به پشتیبانی اطلاع دهید.")


async def send_course_preview(bot, chat_id: int, course_id: int) -> int:
    """Deliver up to three public samples immediately after a learner picks a course."""
    async with SessionFactory() as session:
        rows = (await session.execute(text("""
            SELECT a.media_type, a.telegram_file_id, a.title, a.caption
            FROM course_media_assets m JOIN media_assets a ON a.id=m.media_asset_id
            WHERE m.course_offering_id=:id AND m.is_active=true AND a.is_active=true
              AND m.access_level='public'
            ORDER BY CASE m.purpose WHEN 'cover' THEN 0 WHEN 'sample' THEN 1 ELSE 2 END,
                     m.display_order, m.id
            LIMIT 3
        """), {"id": course_id})).mappings().all()
    if rows:
        await bot.send_message(chat_id, "🎧🎬 نمونه محتوای چندرسانه‌ای این دوره:")
        for row in rows:
            await _send_asset(bot, chat_id, row)
    return len(rows)


async def send_product_cover(bot, chat_id: int, product_id: int) -> int:
    """Show one public cover/sample item in the independent-product catalog."""
    async with SessionFactory() as session:
        row = (await session.execute(text("""
            SELECT a.media_type, a.telegram_file_id, a.title, a.caption
            FROM product_media_assets m JOIN media_assets a ON a.id=m.media_asset_id
            WHERE m.learning_product_id=:id AND m.is_active=true AND a.is_active=true
              AND m.access_level='public'
            ORDER BY CASE m.purpose WHEN 'cover' THEN 0 WHEN 'promo' THEN 1 ELSE 2 END,
                     m.display_order, m.id
            LIMIT 1
        """), {"id": product_id})).mappings().first()
    if row:
        await _send_asset(bot, chat_id, row)
        return 1
    return 0


@router.callback_query(F.data == "admin_dashboard:media")
async def open_media_admin(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    if callback.message:
        await callback.message.answer("مدیریت رسانه و محتوای آموزشی؛ عملیات را از منو انتخاب کنید:", reply_markup=media_admin_menu())
    await callback.answer()


def media_admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ افزودن رسانه به دوره", callback_data="media:add:course"),
         InlineKeyboardButton(text="➕ افزودن رسانه به محصول", callback_data="media:add:product")],
        [InlineKeyboardButton(text="📂 فهرست رسانه‌های دوره‌ها", callback_data="media:list:course"),
         InlineKeyboardButton(text="📂 فهرست رسانه‌های محصولات", callback_data="media:list:product")],
        [InlineKeyboardButton(text="↩️ بازگشت به پنل مدیریت", callback_data="admin_dashboard:home")],
    ])


def media_targets_keyboard(target: str, rows, mode: str = "target") -> InlineKeyboardMarkup:
    buttons = []
    for row in rows:
        label = row["title"] or f"بدون عنوان #{row['id']}"
        buttons.append([InlineKeyboardButton(
            text=f"{label[:45]} · #{row['id']}",
            callback_data=f"media:{mode}:{target}:{row['id']}"
        )])
    buttons.append([InlineKeyboardButton(text="↩️ بازگشت", callback_data="admin_dashboard:home")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def media_purpose_keyboard(target: str, target_id: int) -> InlineKeyboardMarkup:
    names = [("🖼 تصویر اصلی", "cover"), ("🎞 گالری", "gallery"),
             ("📢 معرفی و تبلیغ", "promo"), ("👀 نمونه رایگان", "sample"),
             ("📚 درس و محتوای آموزشی", "lesson")]
    rows = [[InlineKeyboardButton(text=label, callback_data=f"media:purpose:{target}:{target_id}:{purpose}")]
            for label, purpose in names]
    rows.append([InlineKeyboardButton(text="↩️ بازگشت", callback_data=f"media:add:{target}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def media_access_keyboard(target: str, target_id: int, purpose: str) -> InlineKeyboardMarkup:
    names = [("🌍 عمومی و رایگان", "public"),
             ("🎓 زبان‌آموز ثبت‌نام‌شده", "enrolled"),
             ("🔒 فقط پس از پرداخت", "paid")]
    rows = [[InlineKeyboardButton(text=label, callback_data=f"media:access:{target}:{target_id}:{purpose}:{access}")]
            for label, access in names]
    rows.append([InlineKeyboardButton(text="↩️ بازگشت", callback_data=f"media:target:{target}:{target_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def media_items_keyboard(target: str, target_id: int, rows) -> InlineKeyboardMarkup:
    buttons = []
    for row in rows:
        state_label = "فعال" if row["is_active"] else "غیرفعال"
        title = (row["title"] or row["media_type"])[:24]
        buttons.append([InlineKeyboardButton(
            text=f"{title} · {row['purpose']} · {state_label}",
            callback_data=f"media:item:{target}:{row['id']}"
        )])
    buttons.append([InlineKeyboardButton(text="↩️ فهرست دوره‌ها/محصولات", callback_data=f"media:list:{target}")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def media_item_actions_keyboard(target: str, association_id: int, active: bool) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(
        text="👁 پیش‌نمایش رسانه", callback_data=f"media:preview:{target}:{association_id}"
    )]]
    rows.append([InlineKeyboardButton(text="✏️ ویرایش عنوان و توضیحات", callback_data=f"media:edit:{target}:{association_id}")])
    if active:
        rows.append([InlineKeyboardButton(text="غیرفعال‌سازی رسانه", callback_data=f"media:off:{target}:{association_id}")])
    else:
        rows.append([InlineKeyboardButton(text="♻️ فعال‌سازی مجدد رسانه", callback_data=f"media:on:{target}:{association_id}")])
    rows.append([InlineKeyboardButton(text="↩️ بازگشت به فهرست رسانه‌ها", callback_data=f"media:list:{target}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data.startswith("media:add:"))
async def media_add_choose_target(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    target = callback.data.rsplit(":", 1)[-1]
    if target not in {"course", "product"}:
        await callback.answer("گزینه نامعتبر است.", show_alert=True)
        return
    table = "course_offerings" if target == "course" else "learning_products"
    async with SessionFactory() as session:
        rows = (await session.execute(text(
            f"SELECT id, title FROM {table} WHERE is_active=true ORDER BY title"
        ))).mappings().all()
    if not rows:
        await callback.answer("مورد فعالی پیدا نشد.", show_alert=True)
        return
    if callback.message:
        await callback.message.answer("ابتدا دوره یا محصول موردنظر را انتخاب کنید:", reply_markup=media_targets_keyboard(target, rows, mode="target"))
    await callback.answer()


@router.callback_query(F.data.startswith("media:target:"))
async def media_choose_purpose(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id = callback.data.split(":")
    if target not in {"course", "product"} or not raw_id.isdigit():
        await callback.answer("انتخاب نامعتبر است.", show_alert=True)
        return
    if callback.message:
        await callback.message.answer("نوع رسانه را مشخص کنید:", reply_markup=media_purpose_keyboard(target, int(raw_id)))
    await callback.answer()


@router.callback_query(F.data.startswith("media:purpose:"))
async def media_choose_access(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id, purpose = callback.data.split(":")
    if target not in {"course", "product"} or not raw_id.isdigit() or purpose not in {"cover","gallery","promo","sample","lesson"}:
        await callback.answer("انتخاب نامعتبر است.", show_alert=True)
        return
    if callback.message:
        await callback.message.answer("سطح دسترسی این رسانه را انتخاب کنید:", reply_markup=media_access_keyboard(target, int(raw_id), purpose))
    await callback.answer()


@router.callback_query(F.data.startswith("media:access:"))
async def media_start_upload(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id, purpose, access = callback.data.split(":")
    if target not in {"course","product"} or not raw_id.isdigit() or purpose not in {"cover","gallery","promo","sample","lesson"} or access not in {"public","enrolled","paid"}:
        await callback.answer("انتخاب نامعتبر است.", show_alert=True)
        return
    table = "course_offerings" if target == "course" else "learning_products"
    async with SessionFactory() as session:
        exists = await session.scalar(text(f"SELECT EXISTS(SELECT 1 FROM {table} WHERE id=:id AND is_active=true)"), {"id": int(raw_id)})
    if not exists:
        await callback.answer("مورد انتخاب‌شده دیگر فعال نیست.", show_alert=True)
        return
    await state.set_state(MediaUploadStates.waiting_for_file)
    await state.update_data(target=target, target_id=int(raw_id), purpose=purpose, access=access, uploaded_count=0)
    if callback.message:
        await callback.message.answer(
            "فایل‌های آموزشی را یکی‌یکی ارسال کنید یا مستقیماً از کانال آموزشی به همین گفت‌وگو فوروارد کنید. "
            "عکس، ویدئو، صوت و PDF/سند پشتیبانی می‌شود. کپشن هر فایل به‌عنوان توضیح ذخیره می‌شود. "
            "پس از پایان، دکمه «اتمام ثبت فایل‌ها» را بزنید.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="✅ اتمام ثبت فایل‌ها", callback_data="media:finish")],
                [InlineKeyboardButton(text="لغو بارگذاری", callback_data="media:cancel")],
            ]),
        )
    await callback.answer()


@router.callback_query(F.data == "media:finish", MediaUploadStates.waiting_for_file)
async def media_finish_upload(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    data = await state.get_data()
    count = int(data.get("uploaded_count", 0))
    await state.clear()
    if callback.message:
        await callback.message.answer(
            f"ثبت دسته‌ای محتوا پایان یافت. تعداد فایل‌های ثبت‌شده: {count}",
            reply_markup=media_admin_menu(),
        )
    await callback.answer("ثبت فایل‌ها پایان یافت")


@router.callback_query(F.data == "media:cancel", MediaUploadStates.waiting_for_file)
async def media_cancel_from_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.answer("بارگذاری لغو شد.", reply_markup=media_admin_menu())
    await callback.answer("لغو شد")


@router.callback_query(F.data.startswith("media:list:"))
async def media_choose_list_target(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    target = callback.data.rsplit(":",1)[-1]
    if target not in {"course","product"}:
        await callback.answer("گزینه نامعتبر است.", show_alert=True)
        return
    table = "course_offerings" if target == "course" else "learning_products"
    async with SessionFactory() as session:
        rows = (await session.execute(text(f"SELECT id, title FROM {table} WHERE is_active=true ORDER BY title"))).mappings().all()
    if callback.message:
        await callback.message.answer("برای مشاهده رسانه‌ها، مورد را انتخاب کنید:", reply_markup=media_targets_keyboard(target, rows, mode="list_target"))
    await callback.answer()



@router.callback_query(F.data.startswith("media:list_target:"))
async def media_list_target_selected(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id = callback.data.split(":")
    if target not in {"course", "product"} or not raw_id.isdigit():
        await callback.answer("انتخاب نامعتبر است.", show_alert=True)
        return
    table = "course_media_assets" if target == "course" else "product_media_assets"
    fk = "course_offering_id" if target == "course" else "learning_product_id"
    async with SessionFactory() as session:
        rows = (await session.execute(text(
            f"SELECT m.id, a.media_type, a.title, m.purpose, m.access_level, m.is_active FROM {table} m JOIN media_assets a ON a.id=m.media_asset_id WHERE m.{fk}=:id ORDER BY m.display_order, m.id"
        ), {"id": int(raw_id)})).mappings().all()
    if callback.message:
        if rows:
            await callback.message.answer("رسانه‌های متصل؛ برای مدیریت هر مورد انتخابش کنید:", reply_markup=media_items_keyboard(target, int(raw_id), rows))
        else:
            await callback.message.answer("برای این مورد هنوز رسانه‌ای ثبت نشده است.", reply_markup=media_admin_menu())
    await callback.answer()


@router.callback_query(F.data.startswith("media:item:"))
async def media_show_item(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id = callback.data.split(":")
    if target not in {"course","product"} or not raw_id.isdigit():
        await callback.answer("شناسه نامعتبر است.", show_alert=True)
        return
    table = "course_media_assets" if target == "course" else "product_media_assets"
    async with SessionFactory() as session:
        row = (await session.execute(text(f"""
            SELECT m.id, a.media_type, a.title, a.caption, m.purpose, m.access_level, m.is_active
            FROM {table} m JOIN media_assets a ON a.id=m.media_asset_id WHERE m.id=:id
        """), {"id": int(raw_id)})).mappings().first()
    if not row:
        await callback.answer("رسانه پیدا نشد.", show_alert=True)
        return
    detail = f"رسانه #{row['id']}\nنوع: {row['media_type']}\nعنوان: {row['title'] or 'بدون عنوان'}\nکاربرد: {row['purpose']}\nدسترسی: {row['access_level']}\nوضعیت: {'فعال' if row['is_active'] else 'غیرفعال'}"
    if callback.message:
        await callback.message.answer(detail, reply_markup=media_item_actions_keyboard(target, int(raw_id), row["is_active"]))
    await callback.answer()


@router.callback_query(F.data.startswith("media:edit:"))
async def media_edit_metadata_start(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id = callback.data.split(":")
    if target not in {"course", "product"} or not raw_id.isdigit():
        await callback.answer("شناسه نامعتبر است.", show_alert=True)
        return
    table = "course_media_assets" if target == "course" else "product_media_assets"
    async with SessionFactory() as session:
        exists = await session.scalar(text(f"SELECT EXISTS(SELECT 1 FROM {table} WHERE id=:id)"), {"id": int(raw_id)})
    if not exists:
        await callback.answer("رسانه پیدا نشد.", show_alert=True)
        return
    await state.set_state(MediaUploadStates.waiting_for_metadata)
    await state.update_data(media_target=target, association_id=int(raw_id))
    if callback.message:
        await callback.message.answer("عنوان و توضیحات را در یک پیام بفرستید: خط اول عنوان (حداکثر ۲۵۰ نویسه) و خط‌های بعد توضیحات. برای حذف عنوان، خط اول را خالی بگذارید.")
    await callback.answer()


@router.message(MediaUploadStates.waiting_for_metadata)
async def media_edit_metadata_save(message: Message, state: FSMContext) -> None:
    if not message.from_user or not await _is_admin(message.from_user.id):
        await state.clear()
        return
    raw = message.text or ""
    if not raw.strip():
        await message.answer("متن ویرایش خالی است؛ عنوان و توضیحات را ارسال کنید.")
        return
    data = await state.get_data()
    table = "course_media_assets" if data["media_target"] == "course" else "product_media_assets"
    parts = raw.split("\n", 1)
    title = parts[0].strip()[:250] or None
    caption = (parts[1].strip() or None) if len(parts) > 1 else None
    async with SessionFactory() as session:
        result = await session.execute(text(f"""
            UPDATE media_assets a SET title=:title, caption=:caption, updated_at=now()
            FROM {table} m WHERE m.media_asset_id=a.id AND m.id=:id
        """), {"title": title, "caption": caption, "id": data["association_id"]})
        await session.commit()
    await state.clear()
    await message.answer("عنوان و توضیحات رسانه به‌روزرسانی شد." if result.rowcount else "رسانه پیدا نشد.", reply_markup=media_admin_menu())


@router.callback_query(F.data.startswith("media:preview:"))
async def media_preview_from_menu(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id = callback.data.split(":")
    if target not in {"course", "product"} or not raw_id.isdigit():
        await callback.answer("شناسه نامعتبر است.", show_alert=True)
        return
    table = "course_media_assets" if target == "course" else "product_media_assets"
    async with SessionFactory() as session:
        row = (await session.execute(text(f"""
            SELECT a.media_type, a.telegram_file_id, a.title, a.caption
            FROM {table} m JOIN media_assets a ON a.id=m.media_asset_id
            WHERE m.id=:id AND a.is_active=true
        """), {"id": int(raw_id)})).mappings().first()
    if not row:
        await callback.answer("رسانه فعال پیدا نشد.", show_alert=True)
        return
    try:
        if callback.message:
            await _send_asset(callback.bot, callback.message.chat.id, row)
        await callback.answer("پیش‌نمایش ارسال شد.")
    except Exception:
        logger.exception("Admin media preview failed")
        await callback.answer("ارسال پیش‌نمایش ناموفق بود.", show_alert=True)


@router.callback_query(F.data.startswith("media:on:"))
async def media_reactivate_from_menu(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id = callback.data.split(":")
    if target not in {"course", "product"} or not raw_id.isdigit():
        await callback.answer("شناسه نامعتبر است.", show_alert=True)
        return
    table = "course_media_assets" if target == "course" else "product_media_assets"
    async with SessionFactory() as session:
        result = await session.execute(
            text(f"UPDATE {table} SET is_active=true WHERE id=:id AND is_active=false"),
            {"id": int(raw_id)},
        )
        await session.commit()
    if callback.message:
        await callback.message.answer(
            "رسانه دوباره فعال شد." if result.rowcount else "رسانه وجود ندارد یا از قبل فعال است.",
            reply_markup=media_admin_menu(),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("media:off:"))
async def media_deactivate_from_menu(callback: CallbackQuery) -> None:
    if not await _is_admin(callback.from_user.id):
        await callback.answer("فقط مدیر مجاز است.", show_alert=True)
        return
    _, _, target, raw_id = callback.data.split(":")
    if target not in {"course","product"} or not raw_id.isdigit():
        await callback.answer("شناسه نامعتبر است.", show_alert=True)
        return
    table = "course_media_assets" if target == "course" else "product_media_assets"
    async with SessionFactory() as session:
        result = await session.execute(text(f"UPDATE {table} SET is_active=false WHERE id=:id AND is_active=true"), {"id": int(raw_id)})
        await session.commit()
    if callback.message:
        await callback.message.answer("رسانه غیرفعال شد؛ فایل اصلی و سوابق حذف نشد." if result.rowcount else "این رسانه قبلاً غیرفعال شده یا وجود ندارد.", reply_markup=media_admin_menu())
    await callback.answer()


@router.callback_query(F.data.startswith("media:product_preview:"))
async def media_product_preview_callback(callback: CallbackQuery) -> None:
    raw_id = callback.data.rsplit(":",1)[-1]
    if not raw_id.isdigit():
        await callback.answer("شناسه نامعتبر است.", show_alert=True)
        return
    if callback.message:
        await _send_public_media(callback.message, "product", int(raw_id))
    await callback.answer()


@router.callback_query(F.data == "learner:my_learning")
async def learner_my_learning_menu(callback: CallbackQuery) -> None:
    if callback.message:
        await my_learning(callback.message)
    await callback.answer()


@router.message(F.text == "🎧 محتوای آموزشی من")
async def learner_my_learning_message(message: Message) -> None:
    await my_learning(message)

@router.callback_query(F.data.startswith("media:course_preview:"))
async def media_course_preview_callback(callback: CallbackQuery) -> None:
    raw_id = callback.data.rsplit(":", 1)[-1]
    if not raw_id.isdigit():
        await callback.answer("شناسه نامعتبر است.", show_alert=True)
        return
    if callback.message:
        await _send_public_media(callback.message, "course", int(raw_id))
    await callback.answer()

