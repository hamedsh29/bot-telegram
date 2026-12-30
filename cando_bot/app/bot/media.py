"""Admin-managed Telegram media library and learner access delivery."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery
from sqlalchemy import text

from app.config import settings
from app.db.session import SessionFactory

router = Router()
logger = logging.getLogger(__name__)


class MediaUploadStates(StatesGroup):
    waiting_for_file = State()


async def _is_admin(telegram_id: int) -> bool:
    if telegram_id in settings.admin_ids:
        return True
    async with SessionFactory() as session:
        return bool(await session.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM users WHERE telegram_id=:tid AND is_admin=true AND status='active')"
        ), {"tid": telegram_id}))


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
        await state.clear()
        await message.answer(
            f"رسانه با موفقیت ثبت شد. شناسه رسانه: {asset_id}\n"
            f"نوع: {kind} | کاربرد: {data['purpose']} | دسترسی: {data['access']}"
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
        await callback.message.answer(
            "مدیریت رسانه آموزشی کندو\n\n"
            "افزودن رسانه به دوره:\n/media_add course شناسه [sample|cover|gallery|promo|lesson] [public|enrolled|paid]\n\n"
            "افزودن رسانه به محصول:\n/media_add product شناسه [sample|cover|gallery|promo|lesson] [public|enrolled|paid]\n\n"
            "فهرست رسانه‌ها:\n/media_list course شناسه یا /media_list product شناسه\n"
            "غیرفعال‌سازی امن:\n/media_off course شناسه_اتصال یا /media_off product شناسه_اتصال\n\n"
            "نمونه عمومی دوره: /course_media شناسه\n"
            "نمونه عمومی محصول: /product_media شناسه\n"
            "محتوای قابل دسترس زبان‌آموز: /my_learning\n\n"
            "فایل‌ها در تلگرام نگهداری می‌شوند و فقط شناسه و اطلاعاتشان در پایگاه داده ذخیره می‌شود."
        )
    await callback.answer()
