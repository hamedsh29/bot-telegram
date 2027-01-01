from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
import logging
from sqlalchemy import select

from app.bot.keyboards import (
    admin_enrollments_keyboard, admin_students_pagination_keyboard, admin_dashboard_keyboard, teacher_dashboard_keyboard, support_dashboard_keyboard, social_media_dashboard_keyboard, channel_keyboard,
    course_pagination_keyboard, main_menu, registration_courses_keyboard,
)
from app.config import settings
from app.db.models import CourseOffering, Enrollment, LearningProduct, PlacementTest, StudentProfile, User
from app.services.catalog import get_course_offerings
from app.services.registration import parse_registration_details
from app.services.admin_enrollments import decide_enrollment, get_pending_enrollments
from app.services.student_search import search_students
from app.services.student_records import get_student_record, update_student_profile
from app.services.placement import request_placement_test, list_placement_requests, decide_placement_test
from app.services.finance import get_user_financial_summary
from app.services.attendance import (mark_attendance, get_course_attendance_report,
    list_pending_absence_followups, mark_absence_contacted)
from app.services.reports import get_management_summary, get_finance_report, get_debtors_report
from app.services.teacher_reports import (set_teacher_access, submit_weekly_report, list_weekly_reports,
    list_teacher_courses, assign_teacher_course, unassign_teacher_course)
from datetime import date
from app.services.product_orders import (
    create_product_order, submit_manual_payment, review_manual_payment,
    list_pending_product_payments, list_pending_payments, record_payment_refund,
)
from app.services.course_invoices import issue_course_invoice
from app.services.imported_students import list_unlinked_imported_students, link_imported_student
from app.db.session import SessionFactory
from app.bot.media import send_course_preview, send_product_cover
from app.services.staff_tasks import (
    create_staff_task, list_staff_tasks, list_all_staff_tasks, set_social_media_access,
    update_staff_task_status,
)

router = Router()
logger = logging.getLogger(__name__)


async def _send_channel_report(bot, report_text: str, source_message: Message | None = None, payment_id: int | None = None) -> None:
    """Deliver an operational report to the configured CANDO reports channel."""
    channel_id = settings.report_channel_id
    if not channel_id:
        logger.warning("Report channel is not configured; report was not delivered")
        return
    try:
        keyboard = None
        if payment_id is not None:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✅ تأیید پرداخت", callback_data=f"report_payment:{payment_id}:verified"),
                InlineKeyboardButton(text="❌ رد پرداخت", callback_data=f"report_payment:{payment_id}:rejected"),
            ]])
        if source_message is not None:
            await bot.copy_message(
                chat_id=channel_id,
                from_chat_id=source_message.chat.id,
                message_id=source_message.message_id,
                caption=report_text,
                reply_markup=keyboard,
            )
        else:
            await bot.send_message(channel_id, report_text, reply_markup=keyboard)
    except Exception:
        logger.exception("Could not deliver CANDO operational report to channel %s", channel_id)


class RegistrationStates(StatesGroup):
    full_name = State()
    mobile = State()
    birth_date = State()
    age = State()
    national_code = State()
    guardian_name = State()
    father_mobile = State()


class StudentSearchStates(StatesGroup):
    query = State()


class StudentEditStates(StatesGroup):
    details = State()


class AbsenceFollowUpStates(StatesGroup):
    contact_note = State()


class PlacementResultStates(StatesGroup):
    score = State()
    level = State()


class PaymentReviewStates(StatesGroup):
    rejection_reason = State()


async def membership_ok(bot, telegram_id: int) -> bool:
    try:
        member = await bot.get_chat_member(settings.required_channel_id, telegram_id)
        return member.status in {"member", "administrator", "creator"} or (
            member.status == "restricted" and getattr(member, "is_member", False)
        )
    except Exception:
        return False


async def ensure_user(message: Message, verified: bool) -> None:
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
        if user is None:
            user = User(
                telegram_id=message.from_user.id, username=message.from_user.username,
                first_name=message.from_user.first_name, last_name=message.from_user.last_name,
                is_admin=message.from_user.id in settings.admin_ids,
            )
            session.add(user)
        else:
            user.username = message.from_user.username
            user.first_name = message.from_user.first_name
            user.last_name = message.from_user.last_name
        if verified:
            from datetime import datetime, timezone
            user.channel_verified_at = datetime.now(timezone.utc)
        await session.commit()


@router.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer(
            "برای استفاده از امکانات بات، ابتدا عضو کانال رسمی کندو شوید و سپس عضویت را بررسی کنید.",
            reply_markup=channel_keyboard(settings.required_channel_url or None),
        )
        return
    await ensure_user(message, True)
    admin_access = await _admin_user(message.from_user.id)
    role_access = await _menu_roles(message.from_user.id)
    await message.answer(
        "به سامانه هوشمند آموزشی کندو خوش آمدید.",
        reply_markup=main_menu(is_admin=admin_access is not None, **role_access),
    )


@router.callback_query(F.data == "check_membership")
async def check_membership(callback: CallbackQuery) -> None:
    if not await membership_ok(callback.bot, callback.from_user.id):
        await callback.answer("هنوز عضویت شما تأیید نشده است.", show_alert=True)
        return
    if callback.message:
        await ensure_user(callback.message, True)
        admin_access = await _admin_user(callback.from_user.id)
        role_access = await _menu_roles(callback.from_user.id)
        await callback.message.answer(
            "عضویت تأیید شد. به کندو خوش آمدید.",
            reply_markup=main_menu(is_admin=admin_access is not None, **role_access),
        )
    await callback.answer("تأیید شد")


@router.message(F.text == "🛍 محصولات مستقل")
async def independent_products(message: Message) -> None:
    async with SessionFactory() as session:
        products = (await session.scalars(select(LearningProduct).where(
            LearningProduct.is_independent_sale.is_(True), LearningProduct.is_active.is_(True)
        ).order_by(LearningProduct.title))).all()
    if not products:
        await message.answer("در حال حاضر محصول مستقلی برای فروش فعال نیست.")
        return
    lines = ["محصولات مستقل کندو:"]
    buttons = []
    for item in products:
        lines.append(f"• {item.title}\n{item.description or ''}")
        buttons.append([InlineKeyboardButton(text=f"🎬 مشاهده نمونه {item.title[:30]}", callback_data=f"media:product_preview:{item.id}")])
    await message.answer("\n\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


def _format_irr(amount: int) -> str:
    return f"{amount:,} ریال".translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


async def _admin_user(telegram_id: int):
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        if user is None or user.status != "active":
            return None
        if telegram_id in settings.admin_ids and not user.is_admin:
            user.is_admin = True
            await session.commit()
        return user if user.is_admin else None

async def _support_user(telegram_id: int):
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        if user is None or user.status != "active":
            return None
        if telegram_id in settings.admin_ids and not user.is_admin:
            user.is_admin = True
            await session.commit()
        return user if (user.is_admin or user.is_support) else None

async def _menu_roles(telegram_id: int) -> dict[str, bool]:
    """Return only active staff-role flags for the role-specific start menu."""
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        if user is None or user.status != "active":
            return {"is_teacher": False, "is_support": False, "is_social_media": False}
        return {
            "is_teacher": bool(user.is_teacher),
            "is_support": bool(user.is_support),
            "is_social_media": bool(user.is_social_media),
        }


@router.message(Command("support_grant"))
async def grant_support_access(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("این عملیات فقط برای مدیر مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("قالب: /support_grant شناسه_تلگرام")
        return
    target_id = int(parts[1])
    async with SessionFactory() as session:
        target = await session.scalar(select(User).where(User.telegram_id == target_id))
        if target is None:
            await message.answer("کاربر ابتدا باید بات را از دکمهٔ «شروع» فعال کند.")
            return
        target.is_support = True
        from app.db.models import AuditLog
        session.add(AuditLog(actor_user_id=admin.id, action="support_access_granted",
            entity_type="user", entity_id=str(target.id),
            details_json={"telegram_id": target_id}))
        await session.commit()
    await message.answer(f"دسترسی پشتیبانی برای کاربر {target_id} فعال شد.")


@router.message(Command("support_revoke"))
async def revoke_support_access(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("این عملیات فقط برای مدیر مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("قالب: /support_revoke شناسه_تلگرام")
        return
    target_id = int(parts[1])
    async with SessionFactory() as session:
        target = await session.scalar(select(User).where(User.telegram_id == target_id))
        if target is None:
            await message.answer("کاربر پیدا نشد.")
            return
        target.is_support = False
        from app.db.models import AuditLog
        session.add(AuditLog(actor_user_id=admin.id, action="support_access_revoked",
            entity_type="user", entity_id=str(target.id),
            details_json={"telegram_id": target_id}))
        await session.commit()
    await message.answer(f"دسترسی پشتیبانی کاربر {target_id} لغو شد.")


async def _send_pending_enrollments(target, page: int = 1, *, support_readonly: bool = False) -> None:
    async with SessionFactory() as session:
        rows, total = await get_pending_enrollments(session, page=page, page_size=10)
    if not rows:
        await target.answer("در حال حاضر درخواست ثبت‌نام در انتظار بررسی وجود ندارد.")
        return
    lines = [f"درخواست‌های ثبت‌نام در انتظار بررسی | صفحه {page}", ""]
    for enrollment, full_name, mobile, course_title, price_irr, telegram_id in rows:
        lines.append(
            f"درخواست #{enrollment.id}\n"
            f"زبان‌آموز: {full_name}\n"
            f"همراه: {mobile}\n"
            f"دوره: {course_title}\n"
            f"شهریه: {_format_irr(price_irr) if price_irr else 'نیازمند استعلام'}"
        )
    if support_readonly:
        pages = max(1, (total + 9) // 10)
        navigation = []
        if page > 1:
            navigation.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"support_enrollments_page:{page - 1}"))
        if page < pages:
            navigation.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"support_enrollments_page:{page + 1}"))
        keyboard = InlineKeyboardMarkup(inline_keyboard=[navigation]) if navigation else None
        lines.append("نمایش پشتیبانی فقط‌خواندنی است؛ تأیید یا رد ثبت‌نام فقط در اختیار مدیر است.")
        await target.answer("\n\n".join(lines), reply_markup=keyboard)
    else:
        await target.answer(
            "\n\n".join(lines),
            reply_markup=admin_enrollments_keyboard(rows, page=page, total=total),
        )


@router.message(F.text == "🛠 منوی مدیریت")
async def open_admin_menu_from_main(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به منوی مدیریت برای این حساب مجاز نیست.")
        return
    await message.answer(
        "🛠 داشبورد مدیریت کندو\n\nاز بخش موردنظر انتخاب کنید:",
        reply_markup=admin_dashboard_keyboard(),
    )


@router.callback_query(F.data.startswith("main_menu:"))
async def main_menu_action(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        await callback.answer()
        return
    action = callback.data.split(":", 1)[1]
    message = callback.message
    if action == "admin":
        if await _admin_user(callback.from_user.id) is None:
            await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
            return
        await message.answer("🛠 داشبورد مدیریت کندو\\n\\nاز بخش موردنظر انتخاب کنید:", reply_markup=admin_dashboard_keyboard())
    elif action == "teacher":
        async with SessionFactory() as session:
            user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
        if user is None or user.status != "active" or not user.is_teacher:
            await callback.answer("دسترسی پنل مدرس برای این حساب فعال نیست.", show_alert=True)
            return
        await message.answer("🧑‍🏫 پنل مدرس کندو", reply_markup=teacher_dashboard_keyboard())
    elif action == "support_panel":
        if await _support_user(callback.from_user.id) is None:
            await callback.answer("دسترسی پنل پشتیبانی برای این حساب فعال نیست.", show_alert=True)
            return
        await message.answer("📞 پنل پشتیبانی کندو", reply_markup=support_dashboard_keyboard())
    elif action == "social_media":
        async with SessionFactory() as session:
            user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
        if user is None or user.status != "active" or not (user.is_admin or user.is_social_media):
            await callback.answer("دسترسی وظایف شبکه‌های اجتماعی برای این حساب فعال نیست.", show_alert=True)
            return
        await message.answer("📣 پنل شبکه‌های اجتماعی کندو", reply_markup=social_media_dashboard_keyboard())
    elif action == "courses":
        await courses(message)
    elif action == "products":
        await independent_products(message)
    elif action == "registration":
        await registration_start(message, state)
    elif action == "placement":
        await placement_request_start(message)
    elif action == "recommended":
        await learner_recommended_courses(message)
    elif action == "finance":
        await student_financial_status(message)
    elif action == "about":
        await about(message)
    elif action == "support":
        await support(message)
    elif action == "language":
        await message.answer(
            "ابزارهای یادگیری زبان:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🧠 ورود به ابزارهای زبان", callback_data="language:open_tools")],
            ]),
        )
    elif action == "games":
        await message.answer(
            "بازی و سرگرمی:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🎮 مشاهده بازی‌ها", callback_data="language:open_games")],
            ]),
        )
    elif action == "learning":
        await message.answer("محتوای آموزشی:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎧 محتوای آموزشی من", callback_data="learner:my_learning")]
        ]))
    else:
        await callback.answer("گزینه ناشناخته است.", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("admin_dashboard:"))
async def admin_dashboard_action(callback: CallbackQuery, state: FSMContext) -> None:
    if await _admin_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    message = callback.message
    if message is None:
        await callback.answer()
        return
    if action == "enrollments":
        await _send_pending_enrollments(message)
    elif action == "students":
        await state.clear()
        await state.set_state(StudentSearchStates.query)
        await message.answer("عبارت جست‌وجو را ارسال کنید: نام، شماره همراه یا کد ملی. برای انصراف از دکمهٔ «لغو» استفاده کنید.")
    elif action == "management":
        async with SessionFactory() as session:
            summary = await get_management_summary(session)
        await message.answer(
            "📊 خلاصه مدیریتی کندو\n"
            f"ثبت‌نام‌های در انتظار: {summary['pending_enrollments']}\n"
            f"درخواست‌های تعیین سطح باز: {summary['open_placement_tests']}\n"
            f"فاکتورهای دارای مانده: {summary['unpaid_invoice_count']}\n"
            f"مجموع مانده قطعی: {_format_irr(summary['outstanding_irr'])}\n"
            f"پرداخت‌های در انتظار بررسی: {summary['pending_payment_count']}\n"
            f"مبلغ پرداخت‌های در انتظار بررسی: {_format_irr(summary['pending_payment_irr'])}"
        )
    elif action == "finance":
        async with SessionFactory() as session:
            report = await get_finance_report(session)
        await message.answer(
            "💰 گزارش مالی کندو\n"
            f"فاکتورهای دوره: {report['course_invoice_count']} | مبلغ: {_format_irr(report['course_invoice_total_irr'])}\n"
            f"مانده شهریه: {report['course_unpaid_invoice_count']} فاکتور | {_format_irr(report['course_outstanding_irr'])}\n"
            f"فاکتورهای محصولات: {report['product_invoice_count']} | مبلغ: {_format_irr(report['product_invoice_total_irr'])}\n"
            f"مانده محصولات: {report['product_unpaid_invoice_count']} فاکتور | {_format_irr(report['product_outstanding_irr'])}\n"
            f"کل مانده قطعی: {report['unpaid_invoice_count']} فاکتور | {_format_irr(report['outstanding_irr'])}\n"
            f"پرداخت تأییدشده: {report['verified_payment_count']} | {_format_irr(report['verified_payment_irr'])}\n"
            f"در انتظار بررسی: {report['pending_payment_count']} | {_format_irr(report['pending_payment_irr'])}\n"
            f"ردشده: {report['rejected_payment_count']} | بازپرداخت: {report['refunded_payment_count']} مورد، {_format_irr(report['refunded_payment_irr'])}"
        )
    elif action == "debtors":
        async with SessionFactory() as session:
            report = await get_debtors_report(session, limit=10, offset=0)
        lines = [
            "📉 فاکتورهای دارای مانده قطعی",
            f"تعداد: {report['invoice_count']} | مجموع مانده: {_format_irr(report['outstanding_irr'])}",
            "پرداخت‌های در انتظار بررسی از بدهی قطعی کسر نشده‌اند.",
            "",
        ]
        for item in report["rows"]:
            invoice = item["invoice"]
            lines.append(
                f"{invoice.invoice_number} | {item['full_name']} | "
                f"مانده: {_format_irr(item['balance_irr'])}"
            )
        if report["total_pages"] > 1:
            lines.append("\nبرای ادامه فهرست: /debtors 2")
        await message.answer("\n".join(lines))
    elif action == "placement":
        async with SessionFactory() as session:
            rows, total = await list_placement_requests(session, page=1, page_size=10)
        if not rows:
            await message.answer("درخواست تعیین سطحِ باز برای بررسی وجود ندارد.")
        else:
            lines = [f"🎯 درخواست‌های تعیین سطح | {total} مورد", ""]
            keyboard_rows = []
            for item, full_name, mobile, telegram_id in rows:
                lines.append(f"#{item.id} | {full_name} | {mobile} | وضعیت: {item.status}")
                keyboard_rows.append([
                    InlineKeyboardButton(text=f"🗓 زمان‌بندی #{item.id}",
                        callback_data=f"admin_placement_status:scheduled:{item.id}"),
                    InlineKeyboardButton(text=f"▶️ شروع #{item.id}",
                        callback_data=f"admin_placement_status:in_progress:{item.id}"),
                ])
                keyboard_rows.append([
                    InlineKeyboardButton(text=f"✖️ لغو درخواست #{item.id}",
                        callback_data=f"admin_placement_status:cancelled:{item.id}"),
                    InlineKeyboardButton(text=f"📝 ثبت نتیجه #{item.id}",
                        callback_data=f"admin_placement_result:{item.id}")
                ])
            lines.append("برای ثبت نمره و سطح نهایی، از گردش‌کار ثبت نتیجه استفاده می‌شود.")
            await message.answer("\n\n".join(lines),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard_rows))
    elif action == "teachers":
        async with SessionFactory() as session:
            rows = await list_weekly_reports(session, limit=10)
        if not rows:
            await message.answer("هنوز گزارش هفتگی مدرسی ثبت نشده است.")
        else:
            lines = ["🧑‍🏫 ۱۰ گزارش هفتگی اخیر"]
            for report, telegram_id, course_title in rows:
                lines.append(
                    f"#{report.id} | مدرس: {telegram_id} | دوره: {course_title}\n"
                    f"هفته: {report.week_start} | جلسات: {report.sessions_held} | "
                    f"حاضر: {report.present_count} | غایب: {report.absent_count}"
                )
            await message.answer("\n\n".join(lines))
    elif action == "absence":
        async with SessionFactory() as session:
            rows = await list_pending_absence_followups(session, limit=20)
        if not rows:
            await message.answer("غیبتِ در انتظار پیگیری وجود ندارد.")
        else:
            lines = ["📞 غیبت‌های نیازمند پیگیری"]
            for case, session_no, enrollment_id, full_name, mobile, course_title, telegram_id in rows:
                lines.append(
                    f"#{case.id} | {full_name} | {course_title} | جلسه {session_no}\n"
                    f"ثبت نتیجه: /absence_contacted {case.id} توضیح تماس"
                )
            await message.answer("\n\n".join(lines))
    elif action == "product_payments":
        async with SessionFactory() as session:
            rows = await list_pending_payments(session, limit=10)
        if not rows:
            await message.answer("پرداختی در انتظار بررسی نیست.")
        else:
            lines = ["💳 پرداخت‌های دوره‌ها و محصولات مستقل"]
            buttons = []
            for payment, invoice_no, order_no, enrollment_id, user_id, telegram_id in rows:
                source = f"سفارش {order_no}" if order_no else f"ثبت‌نام #{enrollment_id}"
                lines.append(
                    f"پرداخت #{payment.id} | فاکتور {invoice_no} | {source}\n"
                    f"مبلغ: {_format_irr(payment.amount_irr)} | کاربر: {telegram_id}\n"
                    f"رهگیری: {payment.tracking_code or 'ثبت نشده'}"
                )
                buttons.append([
                    InlineKeyboardButton(text=f"✅ تأیید #{payment.id}",
                        callback_data=f"admin_payment_review:{payment.id}:verified"),
                    InlineKeyboardButton(text=f"❌ رد #{payment.id}",
                        callback_data=f"admin_payment_review:{payment.id}:rejected"),
                ])
            await message.answer(
                "\n\n".join(lines),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            )
    elif action == "attendance":
        async with SessionFactory() as session:
            courses = (await session.scalars(
                select(CourseOffering).where(CourseOffering.is_active.is_(True))
                .order_by(CourseOffering.title).limit(20)
            )).all()
        if not courses:
            await message.answer("دوره فعالی برای گزارش حضور و غیاب وجود ندارد.")
        else:
            lines = ["📅 برای مشاهده گزارش حضور و غیاب، شناسه دوره را انتخاب کنید:"]
            lines.extend(f"دوره #{course.id}: {course.title} — /attendance_report {course.id}" for course in courses)
            lines.append("ثبت دستی حضور: /attendance <شناسه ثبت‌نام> <شماره جلسه> <present|absent>")
            await message.answer("\n".join(lines))
    elif action == "home":
        await message.answer("🛠 داشبورد مدیریت کندو", reply_markup=admin_dashboard_keyboard())
    else:
        await callback.answer("گزینه ناشناخته است.", show_alert=True)
        return
    await callback.answer()


@router.callback_query(F.data.startswith("admin_enrollments_page:"))
async def admin_enrollments_page(callback: CallbackQuery) -> None:
    if await _admin_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    if action == "noop":
        await callback.answer()
        return
    try:
        page = max(1, int(action))
    except ValueError:
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return
    if callback.message:
        async with SessionFactory() as session:
            rows, total = await get_pending_enrollments(session, page=page, page_size=10)
        if not rows:
            await callback.message.edit_text("درخواست در انتظاری در این صفحه وجود ندارد.")
        else:
            lines = [f"درخواست‌های ثبت‌نام در انتظار بررسی | صفحه {page}", ""]
            for enrollment, full_name, mobile, course_title, price_irr, telegram_id in rows:
                lines.append(
                    f"درخواست #{enrollment.id}\nزبان‌آموز: {full_name}\nهمراه: {mobile}\n"
                    f"دوره: {course_title}\nشهریه: {_format_irr(price_irr) if price_irr else 'نیازمند استعلام'}"
                )
            await callback.message.edit_text(
                "\n\n".join(lines),
                reply_markup=admin_enrollments_keyboard(rows, page=page, total=total),
            )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_enrollment:"))
async def admin_enrollment_decision(callback: CallbackQuery) -> None:
    admin = await _admin_user(callback.from_user.id)
    if admin is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        _, decision, enrollment_id_raw, page_raw = callback.data.split(":")
        enrollment_id, page = int(enrollment_id_raw), int(page_raw)
    except (ValueError, AttributeError):
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return

    try:
        async with SessionFactory() as session:
            enrollment, telegram_id = await decide_enrollment(
                session, enrollment_id, decision, admin.id
            )
    except LookupError:
        await callback.answer("درخواست پیدا نشد.", show_alert=True)
        return
    except ValueError as exc:
        await callback.answer(str(exc), show_alert=True)
        return

    label = "تأیید شد" if decision == "confirmed" else "رد شد"
    if callback.message:
        await callback.message.edit_text(f"درخواست #{enrollment_id} {label}.")
    await callback.answer(f"درخواست {label}")
    if callback.message:
        await _send_pending_enrollments(callback.message, page=page)


async def _render_student_search(target, query: str, page: int = 1) -> None:
    async with SessionFactory() as session:
        rows, total = await search_students(session, query, page=page, page_size=10)
    if not rows:
        await target.answer("موردی با این مشخصات پیدا نشد.")
        return
    lines = [f"نتایج جست‌وجوی زبان‌آموزان | {total} نتیجه | صفحه {page}", ""]
    for profile, telegram_id in rows:
        national_code = profile.national_code or "ثبت نشده"
        lines.append(
            f"پرونده #{profile.id}\nنام: {profile.full_name}\n"
            f"همراه: {profile.mobile}\nکد ملی: {national_code}\n"
            f"شناسه تلگرام: {telegram_id}"
        )
    buttons = [
        [InlineKeyboardButton(
            text=f"مشاهده پرونده #{profile.id}",
            callback_data=f"admin_student_view:{profile.id}",
        )]
        for profile, _telegram_id in rows
    ]
    pages = max(1, (total + 9) // 10)
    navigation = []
    if page > 1:
        navigation.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"admin_students_page:{page - 1}"))
    navigation.append(InlineKeyboardButton(text=f"{page} از {pages}", callback_data="admin_students_page:noop"))
    if page < pages:
        navigation.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"admin_students_page:{page + 1}"))
    if navigation:
        buttons.append(navigation)
    await target.answer(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )




@router.callback_query(F.data.startswith("admin_student_view:"))
async def admin_student_view(callback: CallbackQuery) -> None:
    if await _admin_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        student_id = int(callback.data.split(":", 1)[1])
        async with SessionFactory() as session:
            record = await get_student_record(session, student_id)
    except (ValueError, LookupError):
        await callback.answer("پرونده پیدا نشد یا شناسه نامعتبر است.", show_alert=True)
        return

    profile = record["profile"]
    lines = [
        f"📁 پرونده زبان‌آموز #{profile.id}",
        f"نام: {profile.full_name}",
        f"همراه: {profile.mobile}",
        f"کد ملی: {profile.national_code or 'ثبت نشده'}",
        f"همراه پدر/سرپرست: {profile.father_mobile or 'ثبت نشده'}",
        f"تاریخ تولد: {profile.birth_date or 'ثبت نشده'}",
        f"نام سرپرست: {profile.guardian_name or 'ثبت نشده'}",
        f"یادداشت: {profile.notes or 'ندارد'}",
        "",
        f"سوابق ثبت‌نام: {len(record['enrollments'])}",
    ]
    for enrollment, course in record["enrollments"][:8]:
        lines.append(f"• {course.title} | وضعیت: {enrollment.status} | کد #{enrollment.id}")
    lines.append(f"سفارش‌های محصولات مستقل: {len(record['product_orders'])}")
    for order in record["product_orders"][:5]:
        lines.append(f"• سفارش {order.order_number} | وضعیت: {order.status} | مبلغ: {_format_irr(order.total_irr)}")
    lines.append(f"فاکتورها (دوره و محصول): {len(record['invoices'])}")
    for invoice in record["invoices"][:5]:
        lines.append(f"• {invoice.invoice_number} | مبلغ: {_format_irr(invoice.amount_irr)}")
    lines.append(f"پرداخت‌های ثبت‌شده: {len(record['payments'])}")
    for payment in record["payments"][:5]:
        lines.append(f"• {_format_irr(payment.amount_irr)} | وضعیت: {payment.status} | کد پیگیری: {payment.tracking_code or '—'}")
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✏️ ویرایش اطلاعات پایه", callback_data=f"admin_student_edit:{profile.id}")
    ]])
    if callback.message:
        await callback.message.answer("\n".join(lines), reply_markup=keyboard)
    await callback.answer()


@router.callback_query(F.data.startswith("admin_student_edit:"))
async def admin_student_edit_start(callback: CallbackQuery, state: FSMContext) -> None:
    if await _admin_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        student_id = int(callback.data.split(":", 1)[1])
        async with SessionFactory() as session:
            record = await get_student_record(session, student_id)
    except (ValueError, LookupError):
        await callback.answer("پرونده پیدا نشد.", show_alert=True)
        return
    profile = record["profile"]
    await state.clear()
    await state.set_state(StudentEditStates.details)
    await state.update_data(student_id=student_id)
    await callback.message.answer(
        "اطلاعات را در دقیقاً ۵ خط و به همین ترتیب بفرستید:\n"
        "۱) نام و نام خانوادگی\n۲) شماره همراه\n۳) کد ملی (برای خالی‌کردن: -)\n"
        "۴) همراه پدر/سرپرست (برای خالی‌کردن: -)\n۵) یادداشت (برای خالی‌کردن: -)\n\n"
        f"مقادیر فعلی:\n{profile.full_name}\n{profile.mobile}\n"
        f"{profile.national_code or '-'}\n{profile.father_mobile or '-'}\n{profile.notes or '-'}\n\n"
        "برای انصراف از دکمهٔ «لغو» استفاده کنید."
    )
    await callback.answer()


@router.message(StudentEditStates.details, F.text)
async def admin_student_edit_save(message: Message, state: FSMContext) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await state.clear()
        await message.answer("دسترسی غیرمجاز است.")
        return
    values = (message.text or "").splitlines()
    if len(values) != 5:
        await message.answer("لطفاً اطلاعات را دقیقاً در ۵ خط ارسال کنید. برای انصراف از دکمهٔ «لغو» استفاده کنید.")
        return
    full_name, mobile, national_code, father_mobile, notes = [v.strip() for v in values]
    try:
        data = await state.get_data()
        async with SessionFactory() as session:
            await update_student_profile(
                session, int(data["student_id"]),
                full_name=full_name, mobile=mobile,
                national_code=None if national_code == "-" else national_code,
                father_mobile=None if father_mobile == "-" else father_mobile,
                notes=None if notes == "-" else notes,
                actor_user_id=admin.id,
            )
    except (LookupError, ValueError) as exc:
        await message.answer(f"ذخیره انجام نشد: {exc}")
        return
    await state.clear()
    await message.answer("اطلاعات پرونده با موفقیت به‌روزرسانی شد و تغییرات در گزارش ممیزی ثبت شد.")


@router.message(Command("cancel"))
async def cancel_admin_flow(message: Message, state: FSMContext) -> None:
    if await state.get_state() is not None:
        await state.clear()
        await message.answer("عملیات جاری لغو شد.")


@router.message(Command("students"))
async def admin_student_search_start(message: Message, state: FSMContext) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به پرونده زبان‌آموزان مجاز نیست.")
        return
    await state.clear()
    await state.set_state(StudentSearchStates.query)
    await message.answer(
        "عبارت جست‌وجو را ارسال کنید: نام یا بخشی از نام، شماره همراه یا کد ملی.\n"
        "برای خروج از دکمهٔ «لغو» استفاده کنید."
    )


@router.message(StudentSearchStates.query, F.text)
async def admin_student_search_query(message: Message, state: FSMContext) -> None:
    if await _admin_user(message.from_user.id) is None:
        await state.clear()
        await message.answer("دسترسی غیرمجاز است.")
        return
    query = (message.text or "").strip()
    if not query or len(query) > 80:
        await message.answer("عبارت جست‌وجو باید بین ۱ تا ۸۰ نویسه باشد. دوباره ارسال کنید.")
        return
    await state.update_data(student_search_query=query)
    try:
        await _render_student_search(message, query, page=1)
    except ValueError as exc:
        await message.answer(str(exc))


@router.callback_query(F.data.startswith("admin_students_page:"))
async def admin_student_search_page(callback: CallbackQuery, state: FSMContext) -> None:
    if await _admin_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    if action == "noop":
        await callback.answer()
        return
    try:
        page = max(1, int(action))
    except ValueError:
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return
    query = (await state.get_data()).get("student_search_query")
    if not query:
        await callback.answer("جست‌وجوی قبلی منقضی شده است؛ از منوی مدیریت دوباره وارد فهرست زبان‌آموزان شوید.", show_alert=True)
        return
    if callback.message:
        await _render_student_search(callback.message, query, page=page)
    await callback.answer()


async def _send_courses(target, page: int = 1) -> None:
    async with SessionFactory() as session:
        offerings, total = await get_course_offerings(session, page=page, page_size=10)
    if total == 0:
        await target.answer("هنوز دوره فعالی در کاتالوگ دوره‌ها ثبت نشده است. لطفاً بعداً مراجعه کنید.")
        return
    lines = [f"📚 دوره‌ها و سطوح آموزشی کندو | صفحه {page}", ""]
    preview_rows = []
    for item in offerings:
        lines.append(f"• {item.title}")
        if item.course_code:
            lines.append(f"  کد: {item.course_code}")
        lines.append(f"  تعداد جلسات: {item.sessions}")
        lines.append(f"  شهریه: {_format_irr(item.price_irr) if item.price_irr else 'نیازمند استعلام'}")
        if item.prerequisite_text:
            lines.append(f"  پیش‌نیاز: {item.prerequisite_text}")
        lines.append("")
        preview_rows.append([InlineKeyboardButton(text=f"🎧 نمونه‌های {item.title[:35]}", callback_data=f"media:course_preview:{item.id}")])
    page_keyboard = course_pagination_keyboard(page, total)
    if page_keyboard:
        preview_rows.extend(page_keyboard.inline_keyboard)
    await target.answer("\n".join(lines).strip(), reply_markup=InlineKeyboardMarkup(inline_keyboard=preview_rows))


@router.message(F.text == "📚 مشاهده دوره‌ها")
async def courses(message: Message) -> None:
    await _send_courses(message, page=1)


@router.callback_query(F.data.startswith("courses:"))
async def course_page(callback: CallbackQuery) -> None:
    action = callback.data.split(":", 1)[1]
    if action == "noop":
        await callback.answer()
        return
    try:
        page = max(1, int(action))
    except ValueError:
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return
    if callback.message:
        await _send_courses(callback.message, page=page)
    await callback.answer()


@router.message(F.text == "ℹ️ درباره کندو")
async def about(message: Message) -> None:
    await message.answer(
        "مرکز زبان انگلیسی کندو، مستقر در پارک علم و فناوری دانشگاه سمنان، از سال ۱۴۰۳ فعالیت می‌کند. "
        "رویکرد آموزشی کندو بر یادگیری موقعیت‌محور، تجربه عملی، فناوری‌های تعاملی، واقعیت مجازی، "
        "محتوای چندرسانه‌ای و پیوند آموزش زبان با فرهنگ بومی استوار است."
    )


@router.message(F.text == "☎️ ارتباط با پشتیبانی")
async def support(message: Message) -> None:
    await message.answer("درخواست شما برای پیگیری به واحد پشتیبانی ارجاع می‌شود. راه ارتباطی رسمی را مدیر سامانه تنظیم می‌کند.")


def _registration_prompt(text: str, *, skip: bool = False) -> InlineKeyboardMarkup:
    rows = []
    if skip:
        rows.append([InlineKeyboardButton(text="⏭ رد کردن این مرحله", callback_data="registration:skip")])
    rows.append([InlineKeyboardButton(text="❌ لغو ثبت‌نام", callback_data="registration:cancel")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _registration_ask(message: Message, state: FSMContext, field: str) -> None:
    prompts = {
        "full_name": ("لطفاً نام و نام خانوادگی زبان‌آموز را وارد کنید.", RegistrationStates.full_name, False),
        "mobile": ("شماره همراه زبان‌آموز را وارد کنید.", RegistrationStates.mobile, False),
        "birth_date": ("تاریخ تولد را وارد کنید. نمونه: ۱۳۷۴/۰۵/۲۹ یا 1995-08-20", RegistrationStates.birth_date, False),
        "age": ("سن زبان‌آموز را به سال وارد کنید.", RegistrationStates.age, False),
        "national_code": ("کد ملی را وارد کنید؛ اگر فعلاً نمی‌خواهید ثبت کنید، «رد کردن» را بزنید.", RegistrationStates.national_code, True),
        "guardian_name": ("نام پدر یا سرپرست را وارد کنید؛ در صورت تمایل می‌توانید رد کنید.", RegistrationStates.guardian_name, True),
        "father_mobile": ("شماره همراه پدر یا سرپرست را وارد کنید؛ در صورت نداشتن یا نخواستن ثبت، عبارت «رد» را بفرستید.", RegistrationStates.father_mobile, False),
    }
    prompt, next_state, optional = prompts[field]
    await state.set_state(next_state)
    await message.answer(prompt, reply_markup=_registration_prompt(prompt, skip=optional))


@router.message(F.text == "📝 ثبت‌نام")
async def registration_start(message: Message, state: FSMContext) -> None:
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer("برای شروع ثبت‌نام ابتدا عضویت کانال کندو را تأیید کنید.",
                             reply_markup=channel_keyboard(settings.required_channel_url or None))
        return
    await state.clear()
    await state.update_data(registration_started=True)
    await message.answer(
        "فرایند تشکیل پرونده آغاز شد. اطلاعات را مرحله‌به‌مرحله دریافت می‌کنیم؛ "
        "در این مرحله هنوز دوره‌ای انتخاب نمی‌شود. ابتدا اطلاعات هویتی و سپس تعیین سطح انجام خواهد شد."
    )
    await _registration_ask(message, state, "full_name")


@router.callback_query(F.data == "registration:cancel")
async def registration_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.answer("فرایند ثبت‌نام لغو شد. هر زمان خواستید از منوی اصلی دوباره شروع کنید.")
    await callback.answer("ثبت‌نام لغو شد")


@router.callback_query(F.data == "registration:skip")
async def registration_skip(callback: CallbackQuery, state: FSMContext) -> None:
    current = await state.get_state()
    next_fields = {
        RegistrationStates.national_code.state: "guardian_name",
        RegistrationStates.guardian_name.state: "father_mobile",
    }
    next_field = next_fields.get(current)
    if not next_field:
        await callback.answer("این مرحله قابل رد کردن نیست.", show_alert=True)
        return
    if callback.message:
        await _persist_registration_progress(callback.from_user.id, await state.get_data())
        await _registration_ask(callback.message, state, next_field)
    await callback.answer()


def _registration_digits(value: str) -> str:
    return value.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).strip()


async def _persist_registration_progress(telegram_id: int, data: dict) -> None:
    # Persist completed profile fields as the learner advances; partial name-only
    # input remains in FSM until the required mobile number is collected.
    if not data.get("full_name") or not data.get("mobile"):
        return
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        if user is None or user.status != "active":
            raise LookupError("حساب کاربری فعال پیدا نشد.")
        profile = await session.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id))
        if profile is None:
            profile = StudentProfile(
                user_id=user.id, full_name=data["full_name"], mobile=data["mobile"],
                birth_date=data.get("birth_date"), age=data.get("age"), national_code=data.get("national_code"),
                guardian_name=data.get("guardian_name"), father_mobile=data.get("father_mobile"),
            )
            session.add(profile)
        else:
            profile.full_name = data["full_name"]
            profile.mobile = data["mobile"]
            if data.get("birth_date"):
                profile.birth_date = data["birth_date"]
            if data.get("age") is not None:
                profile.age = data["age"]
            if data.get("national_code"):
                profile.national_code = data["national_code"]
            if data.get("guardian_name"):
                profile.guardian_name = data["guardian_name"]
            if data.get("father_mobile"):
                profile.father_mobile = data["father_mobile"]
        await session.commit()


@router.message(RegistrationStates.full_name, F.text)
async def registration_name(message: Message, state: FSMContext) -> None:
    value = " ".join((message.text or "").split())
    if len(value) < 3 or len(value) > 250:
        await message.answer("نام و نام خانوادگی معتبر نیست. لطفاً نام کامل را دوباره وارد کنید.")
        return
    await state.update_data(full_name=value)
    await _registration_ask(message, state, "mobile")


@router.message(RegistrationStates.mobile, F.text)
async def registration_mobile(message: Message, state: FSMContext) -> None:
    value = _registration_digits(message.text or "").replace(" ", "").replace("-", "")
    if value.startswith("+98"):
        value = "0" + value[3:]
    if len(value) != 11 or not value.startswith("09") or not value.isdigit():
        await message.answer("شماره همراه معتبر نیست. شماره را با ۰۹ و به‌صورت ۱۱ رقمی وارد کنید.")
        return
    await state.update_data(mobile=value)
    await _persist_registration_progress(message.from_user.id, await state.get_data())
    await _registration_ask(message, state, "birth_date")


@router.message(RegistrationStates.birth_date, F.text)
async def registration_birth_date(message: Message, state: FSMContext) -> None:
    value = _registration_digits(message.text or "").strip().replace("-", "/")
    parts = value.split("/")
    if len(parts) != 3 or not all(part.isdigit() for part in parts) or not (len(parts[0]) == 4 and len(parts[1]) in (1, 2) and len(parts[2]) in (1, 2)):
        await message.answer("تاریخ را به شکل سال/ماه/روز وارد کنید؛ نمونه: ۱۳۷۴/۰۵/۲۹")
        return
    if not (1 <= int(parts[1]) <= 12 and 1 <= int(parts[2]) <= 31):
        await message.answer("ماه یا روز واردشده معتبر نیست. تاریخ را دوباره وارد کنید.")
        return
    value = f"{parts[0]}/{int(parts[1]):02d}/{int(parts[2]):02d}"
    await state.update_data(birth_date=value)
    await _persist_registration_progress(message.from_user.id, await state.get_data())
    await _registration_ask(message, state, "age")


@router.message(RegistrationStates.age, F.text)
async def registration_age(message: Message, state: FSMContext) -> None:
    raw = _registration_digits(message.text or "")
    if not raw.isdigit() or not 1 <= int(raw) <= 100:
        await message.answer("سن باید عددی بین ۱ تا ۱۰۰ باشد. دوباره وارد کنید.")
        return
    await state.update_data(age=int(raw))
    await _persist_registration_progress(message.from_user.id, await state.get_data())
    await _registration_ask(message, state, "national_code")


@router.message(RegistrationStates.national_code, F.text)
async def registration_national_code(message: Message, state: FSMContext) -> None:
    value = _registration_digits(message.text or "").replace(" ", "").replace("-", "")
    if value.lower() in {"رد", "ندارم", "skip"}:
        value = ""
    if value and (len(value) != 10 or not value.isdigit()):
        await message.answer("کد ملی باید ۱۰ رقم باشد یا گزینهٔ رد کردن را انتخاب کنید.")
        return
    await state.update_data(national_code=value or None)
    await _persist_registration_progress(message.from_user.id, await state.get_data())
    await _registration_ask(message, state, "guardian_name")


@router.message(RegistrationStates.guardian_name, F.text)
async def registration_guardian_name(message: Message, state: FSMContext) -> None:
    value = " ".join((message.text or "").split())
    if value.lower() in {"رد", "ندارم", "skip"}:
        value = ""
    if value and len(value) > 250:
        await message.answer("نام واردشده بیش از حد طولانی است. دوباره وارد کنید یا رد کنید.")
        return
    await state.update_data(guardian_name=value or None)
    await _persist_registration_progress(message.from_user.id, await state.get_data())
    await _registration_ask(message, state, "father_mobile")


@router.message(RegistrationStates.father_mobile, F.text)
async def registration_father_mobile(message: Message, state: FSMContext) -> None:
    value = _registration_digits(message.text or "").replace(" ", "").replace("-", "")
    if value.lower() in {"رد", "ندارم", "skip"}:
        value = ""
    if value and (len(value) != 11 or not value.startswith("09") or not value.isdigit()):
        await message.answer("شماره همراه سرپرست باید ۱۱ رقم و با ۰۹ شروع شود یا این مرحله را رد کنید.")
        return
    await state.update_data(father_mobile=value or None)
    data = await state.get_data()
    await _persist_registration_progress(message.from_user.id, data)
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
        if user is None or user.status != "active":
            await message.answer("حساب کاربری فعال پیدا نشد. ابتدا از دکمهٔ «شروع» استفاده کنید.")
            await state.clear()
            return
        profile = await session.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id))
        if profile is None:
            profile = StudentProfile(
                user_id=user.id,
                full_name=data["full_name"],
                mobile=data["mobile"],
                birth_date=data.get("birth_date"),
                age=data.get("age"),
                national_code=data.get("national_code"),
                guardian_name=data.get("guardian_name"),
                father_mobile=data.get("father_mobile"),
            )
            session.add(profile)
        else:
            profile.full_name = data["full_name"]
            profile.mobile = data["mobile"]
            profile.birth_date = data.get("birth_date") or profile.birth_date
            if data.get("age") is not None:
                profile.age = data["age"]
            if data.get("national_code"):
                profile.national_code = data["national_code"]
            profile.guardian_name = data.get("guardian_name") or profile.guardian_name
            profile.father_mobile = data.get("father_mobile") or profile.father_mobile
        await session.commit()
        profile_id = profile.id
        completed_placement = await session.scalar(
            select(PlacementTest).where(
                PlacementTest.student_id == profile_id,
                PlacementTest.status == "completed",
            ).order_by(PlacementTest.created_at.desc(), PlacementTest.id.desc())
        )
        if completed_placement:
            placement_id = completed_placement.id
            placement_exists = True
            placement_completed = True
        else:
            placement_completed = False
            try:
                placement = await request_placement_test(session, profile_id)
                placement_id = placement.id
                placement_exists = False
            except ValueError:
                placement_id = None
                placement_exists = True
    await state.clear()
    summary = (
        "پروندهٔ شما ثبت شد.\n"
        f"نام: {data['full_name']}\n"
        f"همراه: {data['mobile']}\n"
        f"تاریخ تولد: {data.get('birth_date') or 'ثبت نشده'}\n"
        f"سن: {data.get('age') or 'ثبت نشده'}\n"
        f"کد ملی: {'ثبت شد' if data.get('national_code') else 'ثبت نشده'}\n"
        f"سرپرست: {data.get('guardian_name') or 'ثبت نشده'}\n"
        f"همراه سرپرست: {data.get('father_mobile') or 'ثبت نشده'}\n\n"
    )
    if placement_completed:
        summary += "نتیجهٔ تعیین سطح قبلاً ثبت شده است. برای دیدن دوره‌های متناسب، گزینهٔ «🎓 دوره‌های پیشنهادی من» را انتخاب کنید."
    elif placement_exists:
        summary += "درخواست تعیین سطح فعال قبلی شما موجود است و برای پیگیری به واحد آموزش ارجاع شده است."
    else:
        summary += (
            f"درخواست تعیین سطح شما ثبت شد. شماره پیگیری: {placement_id}\n"
            "پس از ثبت نتیجه، دوره‌های متناسب با سطح شما نمایش داده می‌شوند."
        )
    await message.answer(summary)


@router.message(RegistrationStates.full_name)
@router.message(RegistrationStates.mobile)
@router.message(RegistrationStates.birth_date)
@router.message(RegistrationStates.age)
@router.message(RegistrationStates.national_code)
@router.message(RegistrationStates.guardian_name)
@router.message(RegistrationStates.father_mobile)
async def registration_non_text(message: Message) -> None:
    await message.answer("لطفاً پاسخ این مرحله را به‌صورت متن ارسال کنید. برای لغو، دکمهٔ «لغو ثبت‌نام» را بزنید.")


@router.message(Command("cancel"))
async def cancel_registration(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("فرایند جاری لغو شد. برای شروع دوباره از منوی ثبت‌نام استفاده کنید.")


@router.message(F.text == "🎯 تعیین سطح")
async def placement_request_start(message: Message) -> None:
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer("برای استفاده از این بخش ابتدا عضویت کانال کندو را تأیید کنید.",
                             reply_markup=channel_keyboard(settings.required_channel_url or None))
        return
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
        profile = await session.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id)) if user else None
        if profile is None:
            await message.answer("برای درخواست تعیین سطح ابتدا از بخش ثبت‌نام، اطلاعات هویتی و شماره همراه خود را ثبت کنید.")
            return
        try:
            item = await request_placement_test(session, profile.id)
        except ValueError as exc:
            await message.answer("برای شما یک درخواست تعیین سطح فعال وجود دارد. پشتیبانی کندو وضعیت آن را پیگیری می‌کند.")
            return
    await message.answer(
        f"درخواست تعیین سطح شما ثبت شد.\n"
        f"شماره پیگیری: {item.id}\n"
        "وضعیت: در انتظار هماهنگی واحد آموزش.\n"
        "ثبت درخواست به‌معنای تعیین زمان قطعی آزمون نیست."
    )



def _normalize_level(value: str) -> str:
    digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    normalized = value.translate(digits).lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in normalized).split())


def _course_matches_level(course: CourseOffering, level: str) -> bool:
    target = _normalize_level(level)
    title = _normalize_level(course.title)
    if not target or not title:
        return False
    return target in title or title in target


def _placement_course_keyboard(courses) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"{course.title[:45]} · {course.sessions} جلسه",
            callback_data=f"placement_course:{course.id}",
        )]
        for course in courses
    ] + [[InlineKeyboardButton(text="☎️ راهنمایی واحد آموزش", callback_data="placement_course:support")]])


@router.message(F.text == "🎓 دوره‌های پیشنهادی من")
async def learner_recommended_courses(message: Message) -> None:
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer("برای استفاده از این بخش ابتدا عضویت کانال را تأیید کنید.",
                             reply_markup=channel_keyboard(settings.required_channel_url or None))
        return
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
        profile = await session.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id)) if user else None
        placement = await session.scalar(
            select(PlacementTest).where(
                PlacementTest.student_id == profile.id,
                PlacementTest.status == "completed",
            ).order_by(PlacementTest.created_at.desc(), PlacementTest.id.desc())
        ) if profile else None
        if placement is None:
            await message.answer("هنوز نتیجهٔ نهایی تعیین سطح برای پروندهٔ شما ثبت نشده است. پس از تکمیل آزمون، پیشنهاد دوره‌ها در همین بخش نمایش داده می‌شود.")
            return
        courses = (await session.scalars(
            select(CourseOffering).where(CourseOffering.is_active.is_(True)).order_by(CourseOffering.display_order, CourseOffering.id)
        )).all()
        matched = [course for course in courses if _course_matches_level(course, placement.recommended_level or "")]
        level = placement.recommended_level or "ثبت‌نشده"
    if not matched:
        await message.answer(
            f"سطح ثبت‌شدهٔ شما: {level}\n"
            "برای این سطح هنوز دوره‌ای با نام‌گذاری قابل تطبیق در فهرست وجود ندارد. "
            "برای جلوگیری از پیشنهاد اشتباه، انتخاب را به واحد آموزش ارجاع می‌دهیم.",
            reply_markup=_placement_course_keyboard([]),
        )
        return
    await message.answer(
        f"سطح تأییدشدهٔ شما: {level}\n"
        "دوره‌های منطبق با عنوان سطح ثبت‌شده را بررسی کنید و دورهٔ موردنظر را انتخاب کنید. "
        "ثبت درخواست نهایی پس از انتخاب انجام می‌شود.",
        reply_markup=_placement_course_keyboard(matched),
    )


@router.callback_query(F.data.startswith("placement_course:"))
async def learner_choose_placement_course(callback: CallbackQuery) -> None:
    action = callback.data.split(":", 1)[1]
    if action == "support":
        if callback.message:
            await callback.message.answer("درخواست راهنمایی شما باید توسط واحد آموزش بررسی شود. لطفاً از بخش ارتباط با پشتیبانی پیام بگذارید.")
        await callback.answer()
        return
    try:
        course_id = int(action)
    except ValueError:
        await callback.answer("شناسهٔ دوره معتبر نیست.", show_alert=True)
        return
    if not await membership_ok(callback.bot, callback.from_user.id):
        await callback.answer("ابتدا عضویت کانال را تأیید کنید.", show_alert=True)
        return
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
        profile = await session.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id)) if user else None
        placement = await session.scalar(
            select(PlacementTest).where(
                PlacementTest.student_id == profile.id,
                PlacementTest.status == "completed",
            ).order_by(PlacementTest.created_at.desc(), PlacementTest.id.desc())
        ) if profile else None
        course = await session.scalar(select(CourseOffering).where(
            CourseOffering.id == course_id, CourseOffering.is_active.is_(True)
        ))
        if placement is None or course is None or not _course_matches_level(course, placement.recommended_level or ""):
            await callback.answer("این دوره با نتیجهٔ تعیین سطح شما تطبیق ندارد یا دیگر فعال نیست.", show_alert=True)
            return
        existing = await session.scalar(select(Enrollment).where(
            Enrollment.student_id == profile.id,
            Enrollment.course_offering_id == course.id,
            Enrollment.status.in_(["pending", "confirmed", "completed"]),
        ))
        if existing:
            await callback.answer("برای این دوره درخواست فعال یا ثبت‌نام قبلی دارید.", show_alert=True)
            return
        enrollment = Enrollment(student_id=profile.id, course_offering_id=course.id, status="pending")
        session.add(enrollment)
        await session.commit()
        enrollment_id = enrollment.id
        course_title = course.title
        price = course.price_irr
    if callback.message:
        await callback.message.answer(
            "درخواست ثبت‌نام شما ثبت شد.\n"
            f"شماره پیگیری: {enrollment_id}\n"
            f"دوره: {course_title}\n"
            f"شهریه: {_format_irr(price) if price else 'نیازمند استعلام'}\n"
            "وضعیت: در انتظار بررسی واحد آموزش. ثبت درخواست به‌معنای قطعی‌شدن ثبت‌نام یا پرداخت نیست."
        )
    await callback.answer("درخواست ثبت شد")


@router.message(F.text == "💳 وضعیت مالی")
async def student_financial_status(message: Message) -> None:
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer("برای استفاده از این بخش ابتدا عضویت کانال کندو را تأیید کنید.",
                             reply_markup=channel_keyboard(settings.required_channel_url or None))
        return
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
        if user is None:
            await message.answer("حساب کاربری شما پیدا نشد. ابتدا از دکمهٔ «شروع» استفاده کنید.")
            return
        summary = await get_user_financial_summary(session, user.id)
    await message.answer(
        "خلاصه وضعیت مالی شما (همه مبالغ به ریال):\n"
        f"مجموع فاکتورها: {_format_irr(summary['invoice_total_irr'])}\n"
        f"پرداخت‌های تأییدشده: {_format_irr(summary['verified_payments_irr'])}\n"
        f"پرداخت‌های در انتظار بررسی: {_format_irr(summary['pending_payments_irr'])}\n"
        f"پرداخت‌های بازپرداخت‌شده: {_format_irr(summary['refunded_payments_irr'])}\n"
        f"پرداخت‌های ردشده: {_format_irr(summary['rejected_payments_irr'])}\n"
        f"مانده قابل پرداخت: {_format_irr(summary['outstanding_irr'])}\n\n"
        "این گزارش بر اساس فاکتورهای ثبت‌شده در سامانه است."
    )


@router.callback_query(F.data.startswith("admin_placement_status:"))
async def admin_placement_status_action(callback: CallbackQuery) -> None:
    admin = await _admin_user(callback.from_user.id)
    if admin is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        _, status, raw_id = callback.data.split(":", 2)
        test_id = int(raw_id)
        async with SessionFactory() as session:
            item = await decide_placement_test(
                session, test_id, status=status, actor_user_id=admin.id
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await callback.answer(str(exc), show_alert=True)
        return
    except Exception:
        logger.exception("Inline placement status update failed")
        await callback.answer("خطای داخلی هنگام تغییر وضعیت رخ داد.", show_alert=True)
        return
    labels = {"scheduled": "زمان‌بندی شد", "in_progress": "در حال برگزاری است",
              "cancelled": "لغو شد"}
    if callback.message:
        await callback.message.answer(
            f"وضعیت درخواست تعیین سطح #{item.id}: {labels.get(item.status, item.status)}"
        )
    await callback.answer("وضعیت ثبت شد")


@router.callback_query(F.data.startswith("admin_placement_result:"))
async def admin_placement_result_start(callback: CallbackQuery, state: FSMContext) -> None:
    admin = await _admin_user(callback.from_user.id)
    if admin is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        test_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("شناسه درخواست نامعتبر است.", show_alert=True)
        return
    async with SessionFactory() as session:
        item = await session.get(PlacementTest, test_id)
    if item is None or item.status in {"completed", "cancelled"}:
        await callback.answer("این درخواست پیدا نشد یا بسته شده است.", show_alert=True)
        return
    await state.clear()
    await state.update_data(placement_test_id=test_id)
    await state.set_state(PlacementResultStates.score)
    if callback.message:
        await callback.message.answer(
            f"ثبت نتیجه درخواست تعیین سطح #{test_id}\n"
            "نمره را از ۰ تا ۱۰۰ ارسال کنید. برای انصراف از دکمهٔ «لغو» استفاده کنید."
        )
    await callback.answer()


@router.message(PlacementResultStates.score)
async def admin_placement_result_score(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    normalized = raw.translate(str.maketrans(
        "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"
    )).replace("٫", ".")
    try:
        score = float(normalized)
        if not 0 <= score <= 100:
            raise ValueError
    except ValueError:
        await message.answer("نمره معتبر نیست. عددی بین ۰ تا ۱۰۰ وارد کنید.")
        return
    await state.update_data(placement_score=score)
    await state.set_state(PlacementResultStates.level)
    await message.answer("سطح پیشنهادی را دقیقاً وارد کنید (مثلاً Starter یا Pre-Intermediate).")


@router.message(PlacementResultStates.level)
async def admin_placement_result_level(message: Message, state: FSMContext) -> None:
    level = (message.text or "").strip()
    if not level or len(level) > 100:
        await message.answer("نام سطح باید بین ۱ تا ۱۰۰ نویسه باشد. دوباره ارسال کنید.")
        return
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await state.clear()
        await message.answer("دسترسی غیرمجاز است.")
        return
    data = await state.get_data()
    test_id = data.get("placement_test_id")
    score = data.get("placement_score")
    if not isinstance(test_id, int) or score is None:
        await state.clear()
        await message.answer("اطلاعات این فرایند ناقص است. از داشبورد مدیریت دوباره شروع کنید.")
        return
    try:
        async with SessionFactory() as session:
            item = await decide_placement_test(
                session, test_id, status="completed", actor_user_id=admin.id,
                score=score, recommended_level=level,
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await state.clear()
        await message.answer(f"ثبت نتیجه انجام نشد: {exc}")
        return
    except Exception:
        logger.exception("Placement result workflow failed")
        await state.clear()
        await message.answer("خطای داخلی هنگام ثبت نتیجه رخ داد.")
        return
    await state.clear()
    await message.answer(
        f"نتیجه درخواست #{item.id} ثبت شد.\n"
        f"نمره: {score:g} از ۱۰۰\nسطح پیشنهادی: {level}"
    )


@router.message(Command("placement_decide"))
async def admin_placement_decide(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی به تغییر درخواست‌های تعیین سطح مجاز نیست.")
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) < 3:
        await message.answer(
            "قالب دستور:\n"
            "/placement_decide <شناسه> <scheduled|in_progress|cancelled>\n"
            "یا برای ثبت نتیجه:\n"
            "/placement_decide <شناسه> completed <نمره ۰ تا ۱۰۰> <سطح پیشنهادی>"
        )
        return
    try:
        test_id = int(parts[1])
        status = parts[2]
        score = None
        level = None
        if status == "completed":
            if len(parts) != 4:
                raise ValueError("برای تکمیل آزمون، نمره و سطح پیشنهادی را وارد کنید.")
            result_parts = parts[3].split(maxsplit=1)
            if len(result_parts) != 2:
                raise ValueError("قالب نتیجه: نمره سپس سطح پیشنهادی")
            score_text = result_parts[0].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).replace("٫", ".")
            score = float(score_text)
            level = result_parts[1].strip()
        async with SessionFactory() as session:
            item = await decide_placement_test(
                session, test_id, status=status, actor_user_id=admin.id,
                score=score, recommended_level=level,
            )
    except (ValueError, LookupError) as exc:
        await message.answer(f"عملیات انجام نشد: {exc}")
        return
    except Exception:
        await message.answer("خطای داخلی هنگام تغییر درخواست رخ داد. جزئیات در گزارش سرور بررسی شود.")
        return
    await message.answer(f"وضعیت درخواست تعیین سطح #{item.id} به {item.status} تغییر کرد.")


@router.message(Command("placement"))
async def admin_placement_requests(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی به درخواست‌های تعیین سطح مجاز نیست.")
        return
    async with SessionFactory() as session:
        rows, total = await list_placement_requests(session, page=1, page_size=20)
    if not rows:
        await message.answer("درخواست تعیین سطح برای بررسی وجود ندارد.")
        return
    lines = [f"درخواست‌های تعیین سطح باز: {total}", ""]
    for item, full_name, mobile, telegram_id in rows:
        lines.append(f"#{item.id} | {full_name} | {mobile} | تلگرام: {telegram_id} | وضعیت: {item.status}")
    lines.append("\nتغییر وضعیت: /placement_decide <شناسه> <scheduled|in_progress|cancelled>")
    lines.append("ثبت نتیجه از دکمهٔ ثبت نتیجه کنار هر درخواست انجام می‌شود.")
    await message.answer("\n".join(lines))



@router.message(Command("buy_pack"))
async def buy_cando_pack(message: Message) -> None:
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer("برای خرید ابتدا عضو کانال کندو شوید.",
                             reply_markup=channel_keyboard(settings.required_channel_url or None))
        return
    parts = (message.text or "").split()
    try:
        quantity = int(parts[1]) if len(parts) > 1 else 1
        async with SessionFactory() as session:
            user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
            if user is None:
                await message.answer("ابتدا از دکمهٔ «شروع» استفاده کنید تا حساب شما ایجاد شود.")
                return
            order, invoice = await create_product_order(
                session, user_id=user.id, product_code="CandoPack", quantity=quantity,
            )
    except (ValueError, LookupError) as exc:
        await message.answer(f"امکان ثبت سفارش وجود ندارد: {exc}")
        return
    await message.answer(
        "سفارش کندوپک ثبت شد.\n"
        f"شماره سفارش: {order.order_number}\n"
        f"شماره فاکتور: {invoice.invoice_number}\n"
        f"تعداد: {quantity}\n"
        f"مبلغ قابل پرداخت: {_format_irr(invoice.amount_irr)}\n\n"
        "پس از واریز، دستور زیر را ارسال کنید:\n"
        f"/pay_invoice {invoice.invoice_number} <مبلغ به ریال> [کد رهگیری]\n"
        "پرداخت پس از بررسی مدیر تأیید می‌شود."
    )


@router.message(Command("pay_invoice"))
async def pay_product_invoice(message: Message) -> None:
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer("برای ثبت پرداخت ابتدا عضویت کانال را تأیید کنید.",
                             reply_markup=channel_keyboard(settings.required_channel_url or None))
        return
    command_text = message.caption or message.text or ""
    parts = command_text.split(maxsplit=3)
    if len(parts) < 3:
        await message.answer(
            "قالب: /pay_invoice <شماره فاکتور> <مبلغ به ریال> [کد رهگیری]\n"
            "برای ثبت رسید، از گزینهٔ ارسال فیش در منوی امور مالی استفاده کنید."
        )
        return
    receipt_file_id = None
    if message.photo:
        receipt_file_id = message.photo[-1].file_id
    elif message.document:
        mime = (message.document.mime_type or "").lower()
        if mime not in {"application/pdf", "image/jpeg", "image/png", "image/webp"}:
            await message.answer("فرمت رسید باید عکس یا فایل PDF باشد.")
            return
        receipt_file_id = message.document.file_id
    try:
        amount = int(parts[2].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")))
        async with SessionFactory() as session:
            user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
            if user is None:
                await message.answer("ابتدا از دکمهٔ «شروع» استفاده کنید.")
                return
            payment = await submit_manual_payment(
                session, user_id=user.id, invoice_number=parts[1], amount_irr=amount,
                tracking_code=parts[3] if len(parts) > 3 else None,
                receipt_file_id=receipt_file_id,
            )
    except (ValueError, LookupError) as exc:
        await message.answer(f"ثبت پرداخت انجام نشد: {exc}")
        return
    await message.answer(
        f"پرداخت شما با شناسه {payment.id} برای بررسی ثبت شد.\n"
        f"مبلغ: {_format_irr(payment.amount_irr)}\n"
        f"رسید: {'پیوست شد' if receipt_file_id else 'ارسال نشد'}\n"
        "وضعیت: در انتظار تأیید مدیر"
    )
    report_text = (
        f"💳 درخواست پرداخت جدید | شناسه پرداخت: {payment.id}\n"
        f"کاربر تلگرام: {message.from_user.id} | فاکتور: {parts[1]}\n"
        f"مبلغ: {_format_irr(payment.amount_irr)} | رهگیری: {payment.tracking_code or '—'}\n"
        f"رسید: {'پیوست شده' if receipt_file_id else 'ارسال نشده'} | وضعیت: در انتظار بررسی مدیر"
    )
    await _send_channel_report(message.bot, report_text, message if receipt_file_id else None, payment.id)
    if receipt_file_id:
        admin_caption = report_text
        for admin_id in settings.admin_ids:
            try:
                await message.bot.copy_message(
                    chat_id=admin_id, from_chat_id=message.chat.id,
                    message_id=message.message_id,
                )
                await message.bot.send_message(admin_id, admin_caption)
            except Exception:
                logger.exception("Could not deliver payment receipt notification to admin %s", admin_id)


@router.message(Command("course_invoice"))
async def admin_issue_course_invoice(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی غیرمجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("قالب: /course_invoice <شناسه ثبت‌نام تأییدشده>")
        return
    try:
        enrollment_id = int(parts[1])
        async with SessionFactory() as session:
            invoice = await issue_course_invoice(
                session, enrollment_id=enrollment_id, actor_user_id=admin.id
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"صدور فاکتور انجام نشد: {exc}")
        return
    payment_line = (
        f"پرداخت زبان‌آموز: /pay_invoice {invoice.invoice_number} <مبلغ به ریال>"
        if invoice.amount_irr > 0 else "این دوره رایگان است و نیازی به پرداخت ندارد."
    )
    await message.answer(
        f"فاکتور دوره آماده است.\nشماره: {invoice.invoice_number}\n"
        f"مبلغ: {_format_irr(invoice.amount_irr)}\n{payment_line}"
    )


@router.message(Command("payments"))
@router.message(Command("pack_payments"))
async def admin_pack_payments(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی غیرمجاز است.")
        return
    async with SessionFactory() as session:
        rows = await list_pending_payments(session, limit=30)
    if not rows:
        await message.answer("پرداختی در انتظار بررسی نیست.")
        return
    lines = ["تمام پرداخت‌های در انتظار بررسی (دوره و محصول مستقل):"]
    for payment, invoice_no, order_no, enrollment_id, user_id, telegram_id in rows:
        source = f"سفارش {order_no}" if order_no else f"ثبت‌نام #{enrollment_id}"
        lines.append(
            f"پرداخت #{payment.id} | فاکتور {invoice_no} | {source}\n"
            f"مبلغ: {_format_irr(payment.amount_irr)} | کاربر: {telegram_id}\n"
            f"رهگیری: {payment.tracking_code or 'ثبت نشده'}\n"
            f"تأیید: /pack_payment_decide {payment.id} verified\n"
            f"رد: /pack_payment_decide {payment.id} rejected"
        )
    await message.answer("\n\n".join(lines))


@router.callback_query(F.data.startswith("report_payment:"))
async def report_channel_payment_decision(callback: CallbackQuery) -> None:
    admin = await _admin_user(callback.from_user.id)
    if admin is None:
        await callback.answer("این عملیات فقط برای مدیر مجاز است.", show_alert=True)
        return
    try:
        _, payment_id_raw, decision = callback.data.split(":")
        payment_id = int(payment_id_raw)
        if decision not in {"verified", "rejected"}:
            raise ValueError
        async with SessionFactory() as session:
            payment, telegram_id = await review_manual_payment(
                session, payment_id=payment_id, actor_user_id=admin.id, decision=decision,
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await callback.answer(f"بررسی انجام نشد: {exc}", show_alert=True)
        return
    except Exception:
        logger.exception("Channel payment review failed for payment %s", callback.data)
        await callback.answer("خطای داخلی در بررسی پرداخت.", show_alert=True)
        return
    status_label = "تأیید شد" if decision == "verified" else "رد شد"
    if callback.message:
        current = callback.message.caption or callback.message.text or f"پرداخت #{payment_id}"
        updated = f"{current}\n\n🛡 وضعیت نهایی: {status_label} توسط مدیر"
        try:
            if callback.message.photo or callback.message.document:
                await callback.message.edit_caption(caption=updated, reply_markup=None)
            else:
                await callback.message.edit_text(updated, reply_markup=None)
        except Exception:
            logger.exception("Could not update payment report message %s", payment_id)
    await callback.answer(f"پرداخت #{payment_id} {status_label}")

@router.callback_query(F.data.startswith("admin_payment_review:"))
async def admin_payment_review_start(callback: CallbackQuery, state: FSMContext) -> None:
    admin = await _admin_user(callback.from_user.id)
    if admin is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        _, payment_id_raw, decision = callback.data.split(":")
        payment_id = int(payment_id_raw)
    except (ValueError, AttributeError):
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return
    if decision == "rejected":
        await state.clear()
        await state.set_state(PaymentReviewStates.rejection_reason)
        await state.update_data(payment_id=payment_id)
        if callback.message:
            await callback.message.answer(
                f"دلیل رد پرداخت #{payment_id} را بنویسید.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="↩️ انصراف", callback_data="admin_payment_review_cancel")
                ]]),
            )
        await callback.answer("در انتظار ثبت دلیل رد")
        return
    if decision != "verified":
        await callback.answer("تصمیم نامعتبر است.", show_alert=True)
        return
    try:
        async with SessionFactory() as session:
            payment, telegram_id = await review_manual_payment(
                session, payment_id=payment_id, actor_user_id=admin.id,
                decision="verified", rejection_reason=None,
            )
    except (ValueError, LookupError) as exc:
        await callback.answer(f"بررسی پرداخت انجام نشد: {exc}", show_alert=True)
        return
    except Exception:
        logger.exception("Admin payment approval failed")
        await callback.answer("خطای داخلی هنگام بررسی پرداخت رخ داد.", show_alert=True)
        return
    if callback.message:
        await callback.message.answer(
            f"پرداخت #{payment.id} با موفقیت تأیید شد. وضعیت: {payment.status}"
        )
    await callback.answer("پرداخت تأیید شد")


@router.callback_query(F.data == "admin_payment_review_cancel")
async def admin_payment_review_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    admin = await _admin_user(callback.from_user.id)
    if admin is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    await state.clear()
    if callback.message:
        await callback.message.answer("فرایند بررسی پرداخت لغو شد.")
    await callback.answer("لغو شد")


@router.message(PaymentReviewStates.rejection_reason, F.text)
async def admin_payment_rejection_reason(message: Message, state: FSMContext) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await state.clear()
        await message.answer("دسترسی غیرمجاز است.")
        return
    reason = (message.text or "").strip()
    if not reason or len(reason) > 500:
        await message.answer("دلیل رد باید بین ۱ تا ۵۰۰ نویسه باشد.")
        return
    data = await state.get_data()
    try:
        payment_id = int(data["payment_id"])
        async with SessionFactory() as session:
            payment, telegram_id = await review_manual_payment(
                session, payment_id=payment_id, actor_user_id=admin.id,
                decision="rejected", rejection_reason=reason,
            )
    except (KeyError, ValueError, LookupError) as exc:
        await state.clear()
        await message.answer(f"رد پرداخت انجام نشد: {exc}")
        return
    except Exception:
        logger.exception("Admin payment rejection failed")
        await state.clear()
        await message.answer("خطای داخلی هنگام رد پرداخت رخ داد.")
        return
    await state.clear()
    await message.answer(f"پرداخت #{payment.id} رد شد. دلیل ثبت‌شده: {reason}")


@router.message(Command("payment_decide"))
@router.message(Command("pack_payment_decide"))
async def admin_pack_payment_decide(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی غیرمجاز است.")
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) < 3 or parts[2] not in {"verified", "rejected"}:
        await message.answer(
            "قالب: /pack_payment_decide <شناسه پرداخت> <verified|rejected> [دلیل رد]"
        )
        return
    try:
        payment_id = int(parts[1])
        reason = parts[3] if len(parts) > 3 else None
        async with SessionFactory() as session:
            payment, telegram_id = await review_manual_payment(
                session, payment_id=payment_id, actor_user_id=admin.id,
                decision=parts[2], rejection_reason=reason,
            )
    except (ValueError, LookupError) as exc:
        await message.answer(f"بررسی پرداخت انجام نشد: {exc}")
        return
    except Exception:
        await message.answer("خطای داخلی هنگام بررسی پرداخت رخ داد.")
        return
    await message.answer(f"پرداخت #{payment.id} بررسی شد: {payment.status}")


@router.message(Command("payment_refund"))
async def admin_record_payment_refund(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی غیرمجاز است.")
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer(
            "قالب: /payment_refund <شناسه پرداخت> [دلیل]\n"
            "فقط پس از انجام واقعی انتقال وجه بازگشت، سابقه آن را ثبت کنید."
        )
        return
    try:
        payment_id = int(parts[1])
        reason = parts[2] if len(parts) > 2 else None
        async with SessionFactory() as session:
            payment, _ = await record_payment_refund(
                session, payment_id=payment_id, actor_user_id=admin.id, reason=reason,
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"ثبت بازپرداخت انجام نشد: {exc}")
        return
    except Exception:
        await message.answer("خطای داخلی هنگام ثبت بازپرداخت رخ داد.")
        return
    await message.answer(
        f"سابقه بازپرداخت کامل پرداخت #{payment.id} به مبلغ "
        f"{_format_irr(payment.amount_irr)} ثبت شد. انتقال وجه توسط بات انجام نشده است."
    )


@router.message(Command("attendance"))
async def admin_mark_attendance(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی به ثبت حضور و غیاب مجاز نیست.")
        return
    parts = (message.text or "").split()
    if len(parts) != 4:
        await message.answer(
            "قالب: /attendance <شناسه ثبت‌نام> <شماره جلسه> <present|absent>\n"
            "نمونه: /attendance 25 3 present"
        )
        return
    digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    try:
        enrollment_id = int(parts[1].translate(digits))
        session_number = int(parts[2].translate(digits))
        status = parts[3].lower()
        if status not in {"present", "absent", "حاضر", "غایب"}:
            raise ValueError("وضعیت باید present یا absent باشد.")
        attended = status in {"present", "حاضر"}
        async with SessionFactory() as session:
            record, previous = await mark_attendance(
                session, enrollment_id, session_number, attended, admin.id
            )
    except LookupError as exc:
        await message.answer(f"ثبت انجام نشد: {exc}")
        return
    except ValueError as exc:
        await message.answer(f"ورودی نامعتبر است: {exc}")
        return
    action = "حاضر" if record.attended else "غایب"
    previous_label = "ثبت اولیه" if previous is None else ("حاضر" if previous else "غایب")
    await message.answer(
        f"وضعیت حضور ثبت‌نام #{record.enrollment_id} در جلسه {record.session_number}: {action}.\n"
        f"وضعیت قبلی: {previous_label}."
    )


@router.message(Command("attendance_report"))
async def admin_attendance_report(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به گزارش حضور و غیاب مجاز نیست.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("قالب: /attendance_report <شناسه دوره>")
        return
    try:
        course_id = int(parts[1].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")))
        async with SessionFactory() as session:
            report = await get_course_attendance_report(session, course_id)
    except (ValueError, LookupError) as exc:
        await message.answer(f"گزارش تهیه نشد: {exc}")
        return
    lines = [
        f"گزارش حضور و غیاب: {report['course_title']} (دوره #{report['course_id']})",
        f"ثبت‌نام فعال: {report['enrollment_count']}",
        f"جلسات ثبت‌شده: {report['recorded_sessions']}",
        f"مجموع حضور: {report['present_count']} | مجموع غیبت: {report['absent_count']}",
        "", "جزئیات زبان‌آموزان:"
    ]
    for student in report["students"]:
        recorded = student["recorded_sessions"]
        present = student["present_count"]
        rate = round((present / recorded) * 100) if recorded else 0
        lines.append(
            f"#{student['enrollment_id']} | {student['full_name']} | {student['mobile']}\n"
            f"حضور: {present} | غیبت: {student['absent_count']} | جلسات ثبت‌شده: {recorded} | حضور: {rate}%"
        )
    await message.answer("\n".join(lines))


@router.message(Command("reports"))
async def admin_management_reports(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به گزارش‌های مدیریتی مجاز نیست.")
        return
    async with SessionFactory() as session:
        summary = await get_management_summary(session)
    await message.answer(
        "خلاصه مدیریتی کندو\n"
        f"ثبت‌نام‌های در انتظار: {summary['pending_enrollments']}\n"
        f"درخواست‌های تعیین سطح باز: {summary['open_placement_tests']}\n"
        f"فاکتورهای دارای مانده: {summary['unpaid_invoice_count']}\n"
        f"مجموع مانده قطعی: {_format_irr(summary['outstanding_irr'])}\n"
        f"پرداخت‌های در انتظار بررسی: {summary['pending_payment_count']}\n"
        f"مبلغ پرداخت‌های در انتظار بررسی: {_format_irr(summary['pending_payment_irr'])}\n\n"
        "مانده قطعی فقط با پرداخت‌های تأییدشده کاهش می‌یابد؛ پرداخت‌های در انتظار بررسی جداگانه نمایش داده می‌شوند.\n\n"
        "گزارش تفکیکی: /finance_report | فاکتورهای بدهکار: /debtors"
    )


@router.message(Command("finance_report"))
async def admin_finance_report(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به گزارش مالی مجاز نیست.")
        return
    async with SessionFactory() as session:
        report = await get_finance_report(session)
    await message.answer(
        "گزارش مالی تفکیکی کندو (تمام دوره)\n\n"
        "📚 دوره‌های آموزشی\n"
        f"تعداد فاکتورها: {report['course_invoice_count']}\n"
        f"مجموع مبلغ فاکتورها: {_format_irr(report['course_invoice_total_irr'])}\n\n"
        "🛍 محصولات مستقل (از جمله CandoPack)\n"
        f"تعداد فاکتورها: {report['product_invoice_count']}\n"
        f"مجموع مبلغ فاکتورها: {_format_irr(report['product_invoice_total_irr'])}\n"
        f"تعداد سفارش‌های محصول: {report['product_order_count']}\n"
        f"مجموع مبلغ سفارش‌ها: {_format_irr(report['product_order_total_irr'])}\n\n"
        "💳 وضعیت پرداخت‌ها\n"
        f"پرداخت تأییدشده: {report['verified_payment_count']} مورد | {_format_irr(report['verified_payment_irr'])}\n"
        f"در انتظار بررسی: {report['pending_payment_count']} مورد | {_format_irr(report['pending_payment_irr'])}\n"
        f"پرداخت ردشده: {report['rejected_payment_count']} مورد\n"
        f"بازپرداخت ثبت‌شده: {report['refunded_payment_count']} مورد | {_format_irr(report['refunded_payment_irr'])}\n"
        f"فاکتورهای دارای مانده: {report['unpaid_invoice_count']} مورد | {_format_irr(report['outstanding_irr'])}\n"
        f"مانده شهریه: {report['course_unpaid_invoice_count']} فاکتور | {_format_irr(report['course_outstanding_irr'])}\n"
        f"مانده محصولات: {report['product_unpaid_invoice_count']} فاکتور | {_format_irr(report['product_outstanding_irr'])}\n\n"
        "تمام مبالغ به ریال هستند. این گزارش مجموع فاکتورها، سفارش‌ها و پرداخت‌ها را جداگانه نشان می‌دهد؛ "
        "بنابراین این ارقام نباید با یکدیگر جمع شوند."
    )


@router.message(Command("debtors"))
async def admin_debtors_report(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به گزارش بدهکاران مجاز نیست.")
        return
    try:
        page = int((message.text or "").split(maxsplit=1)[1]) if len((message.text or "").split(maxsplit=1)) > 1 else 1
        if page < 1:
            raise ValueError
    except ValueError:
        await message.answer("شماره صفحه نامعتبر است. نمونه: /debtors 2")
        return
    page_size = 10
    async with SessionFactory() as session:
        report = await get_debtors_report(session, limit=page_size, offset=(page - 1) * page_size)
    if page > report["total_pages"]:
        await message.answer(f"این صفحه وجود ندارد. آخرین صفحه: {report['total_pages']}")
        return
    header = (
        "گزارش فاکتورهای دارای مانده قطعی\n"
        f"صفحه {page} از {report['total_pages']}\n"
        f"تعداد کل فاکتورهای دارای مانده: {report['invoice_count']}\n"
        f"مجموع مانده قطعی: {_format_irr(report['outstanding_irr'])}\n"
        "پرداخت‌های در انتظار بررسی از بدهی قطعی کسر نشده‌اند."
    )
    if not report["rows"]:
        await message.answer(header + "\n\nدر حال حاضر فاکتور دارای مانده‌ای وجود ندارد.")
        return
    chunks = [header]
    for index, item in enumerate(report["rows"], start=1):
        invoice = item["invoice"]
        source = "دوره آموزشی" if invoice.enrollment_id else "محصول مستقل"
        due = invoice.due_at.strftime("%Y-%m-%d") if invoice.due_at else "تعیین نشده"
        chunks.append(
            f"فاکتور {invoice.invoice_number} | {source}\n"
            f"{item['full_name']} | همراه: {item['mobile']}\n"
            f"مبلغ فاکتور: {_format_irr(invoice.amount_irr)}\n"
            f"پرداخت تأییدشده: {_format_irr(item['verified_irr'])}\n"
            f"در انتظار بررسی: {_format_irr(item['pending_irr'])}\n"
            f"مانده قطعی: {_format_irr(item['balance_irr'])} | سررسید: {due}"
        )
        if index % 5 == 0:
            await message.answer("\n\n".join(chunks))
            chunks = []
    if chunks:
        await message.answer("\n\n".join(chunks))
    if page < report["total_pages"]:
        await message.answer(f"برای صفحه بعد: /debtors {page + 1} | صفحه قبل: /debtors {max(1, page - 1)}")
    elif page > 1:
        await message.answer(f"برای صفحه قبل: /debtors {page - 1}")


@router.message(Command("imported_students"))
async def admin_imported_students(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی به پرونده‌های واردشده مجاز نیست.")
        return
    parts = (message.text or "").split(maxsplit=1)
    try:
        page = int(parts[1].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))) if len(parts) > 1 else 1
        async with SessionFactory() as session:
            report = await list_unlinked_imported_students(session, page=page, page_size=10)
    except ValueError:
        await message.answer("شماره صفحه نامعتبر است. نمونه: /imported_students 2")
        return
    lines = [
        f"پرونده‌های واردشده و هنوز متصل‌نشده | صفحه {page} از {report['total_pages']}",
        f"تعداد باقی‌مانده: {report['total']}",
        "برای اتصال، ابتدا شناسه تلگرام را با خود هنرجو تطبیق دهید؛ شماره همراه فقط چهار رقم آخر نمایش داده می‌شود.",
        "",
    ]
    for item in report["rows"]:
        mobile = (item.student_mobile or "").strip()
        masked_mobile = f"***{mobile[-4:]}" if mobile else "ثبت نشده"
        lines.append(
            f"پرونده واردشده #{item.id} | ردیف منبع {item.source_row_number}\n"
            f"نام: {item.full_name or 'ثبت نشده'} | همراه: {masked_mobile}\n"
            f"کد ملی: {'ثبت شده' if item.national_code else 'ثبت نشده'}"
        )
    if not report["rows"]:
        lines.append("پرونده متصل‌نشده‌ای باقی نمانده است.")
    if page < report["total_pages"]:
        lines.append(f"صفحه بعد: /imported_students {page + 1}")
    await message.answer("\n\n".join(lines))


@router.message(Command("imported_link"))
async def admin_link_imported_student(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("اتصال پرونده واردشده فقط برای مدیر مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3:
        await message.answer(
            "قالب: /imported_link <شناسه پرونده واردشده> <شناسه تلگرام>\n"
            "کاربر مقصد باید قبلاً بات را فعال کرده باشد."
        )
        return
    try:
        imported_id = int(parts[1].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")))
        telegram_id = int(parts[2].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")))
        if imported_id < 1 or telegram_id < 1:
            raise ValueError("شناسه‌ها باید مثبت باشند.")
        async with SessionFactory() as session:
            item, profile = await link_imported_student(
                session,
                imported_student_id=imported_id,
                telegram_id=telegram_id,
                actor_user_id=admin.id,
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"اتصال انجام نشد: {exc}")
        return
    except Exception:
        await message.answer("خطای داخلی هنگام اتصال پرونده رخ داد؛ هیچ تأیید موفقیتی ثبت نشده است.")
        return
    await message.answer(
        f"پرونده واردشده #{item.id} به پرونده زبان‌آموز #{profile.id} متصل شد.\n"
        "اتصال با اقدام صریح مدیر انجام شد و در گزارش ممیزی ثبت شده است."
    )


@router.message(Command("teacher_access"))
async def admin_teacher_access(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی غیرمجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or parts[2] not in {"on", "off"}:
        await message.answer("قالب: /teacher_access <شناسه تلگرام> <on|off>\nکاربر باید قبلاً بات را فعال کرده باشد.")
        return
    try:
        telegram_id = int(parts[1].translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")))
        async with SessionFactory() as session:
            user = await set_teacher_access(session, telegram_id, parts[2] == "on", admin.id)
    except (ValueError, LookupError) as exc:
        await message.answer(f"تغییر دسترسی انجام نشد: {exc}")
        return
    await message.answer(f"دسترسی مدرس برای کاربر {user.telegram_id}: {'فعال' if user.is_teacher else 'غیرفعال'}")


@router.message(Command("teacher_assign"))
async def admin_teacher_assign_course(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی غیرمجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3:
        await message.answer("قالب: /teacher_assign <شناسه تلگرام مدرس> <شناسه دوره>")
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        teacher_id, course_id = int(parts[1].translate(digits)), int(parts[2].translate(digits))
        async with SessionFactory() as session:
            await assign_teacher_course(
                session, teacher_telegram_id=teacher_id, course_id=course_id, actor_user_id=admin.id
            )
    except (ValueError, LookupError) as exc:
        await message.answer(f"اختصاص دوره انجام نشد: {exc}")
        return
    await message.answer(f"دوره #{course_id} به مدرس {teacher_id} اختصاص داده شد.")


@router.message(Command("teacher_unassign"))
async def admin_teacher_unassign_course(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی غیرمجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3:
        await message.answer("قالب: /teacher_unassign <شناسه تلگرام مدرس> <شناسه دوره>")
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        teacher_id, course_id = int(parts[1].translate(digits)), int(parts[2].translate(digits))
        async with SessionFactory() as session:
            removed = await unassign_teacher_course(
                session, teacher_telegram_id=teacher_id, course_id=course_id, actor_user_id=admin.id
            )
    except (ValueError, LookupError) as exc:
        await message.answer(f"لغو تخصیص دوره انجام نشد: {exc}")
        return
    await message.answer("تخصیص دوره لغو شد." if removed else "این دوره قبلاً به این مدرس اختصاص نداشته است.")


@router.message(Command("teacher"))
async def teacher_panel(message: Message) -> None:
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
    if user is None or not user.is_teacher:
        await message.answer("دسترسی پنل مدرس برای این حساب فعال نیست.")
        return
    await message.answer("🧑‍🏫 پنل مدرس کندو", reply_markup=teacher_dashboard_keyboard())


@router.callback_query(F.data.startswith("teacher_dashboard:"))
async def teacher_dashboard_action(callback: CallbackQuery) -> None:
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
    if user is None or not user.is_teacher:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    if callback.message:
        if action == "report":
            await callback.message.answer(
                "برای ثبت گزارش هفتگی از این قالب استفاده کنید:\n"
                "/teacher_report <شناسه دوره> <تاریخ شروع هفته YYYY-MM-DD> <جلسات> <حاضر> <غایب> | <مباحث> | <چالش‌ها>"
            )
        elif action == "courses":
            async with SessionFactory() as session:
                courses = await list_teacher_courses(session, user.id)
            if not courses:
                await callback.message.answer("هنوز دوره‌ای به حساب شما اختصاص داده نشده است. با مدیر کندو هماهنگ کنید.")
            else:
                buttons = [[InlineKeyboardButton(text=f"👥 فهرست {course.title[:38]}", callback_data=f"teacher_roster:{course.id}")] for course in courses[:40]]
                lines = ["📚 دوره‌های اختصاص‌یافته به شما:"]
                lines.extend(f"#{course.id} | {course.title}" for course in courses)
                await callback.message.answer("\n".join(lines))
                await callback.message.answer("برای مشاهدهٔ فهرست زبان‌آموزان، کلاس را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        elif action == "attendance":
            async with SessionFactory() as session:
                courses = await list_teacher_courses(session, user.id)
            if not courses:
                await callback.message.answer("هنوز دوره‌ای به حساب شما اختصاص داده نشده است.")
            else:
                buttons = [[InlineKeyboardButton(text=f"📅 {course.title[:42]}", callback_data=f"teacher_att_course:{course.id}")] for course in courses[:40]]
                await callback.message.answer("برای ثبت حضور و غیاب، کلاس را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        else:
            await callback.answer("گزینه ناشناخته است.", show_alert=True)
            return
    await callback.answer()


@router.callback_query(F.data.startswith("teacher_roster:"))
async def teacher_course_roster(callback: CallbackQuery) -> None:
    try:
        parts = callback.data.split(":")
        course_id = int(parts[1])
        page = int(parts[2]) if len(parts) == 3 else 1
        if page < 1:
            raise ValueError
    except (ValueError, IndexError):
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return
    async with SessionFactory() as session:
        teacher = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
        if teacher is None or not teacher.is_teacher:
            await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
            return
        try:
            courses = await list_teacher_courses(session, teacher.id)
            if course_id not in {course.id for course in courses}:
                raise PermissionError("این کلاس به شما اختصاص داده نشده است.")
            report = await get_course_attendance_report(session, course_id)
        except (ValueError, LookupError, PermissionError) as exc:
            await callback.answer(str(exc), show_alert=True)
            return
    page_size = 20
    total_pages = max(1, (len(report["students"]) + page_size - 1) // page_size)
    if page > total_pages:
        await callback.answer("این صفحه وجود ندارد.", show_alert=True)
        return
    students = report["students"][(page - 1) * page_size:page * page_size]
    lines = [f"👥 فهرست زبان‌آموزان | {report['course_title']}",
             f"تعداد ثبت‌نام فعال: {report['enrollment_count']} | صفحه {page} از {total_pages}", ""]
    lines.extend(f"{(page - 1) * page_size + i}. {student['full_name']} | {student['mobile']} | ثبت حضور: {student['recorded_sessions']} جلسه"
                 for i, student in enumerate(students, 1))
    navigation = []
    if page > 1:
        navigation.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"teacher_roster:{course_id}:{page - 1}"))
    if page < total_pages:
        navigation.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"teacher_roster:{course_id}:{page + 1}"))
    markup = InlineKeyboardMarkup(inline_keyboard=[navigation]) if navigation else None
    if callback.message:
        await callback.message.answer("\\n".join(lines), reply_markup=markup)
    await callback.answer()


@router.callback_query(F.data.startswith("teacher_att_course:"))
async def teacher_attendance_course(callback: CallbackQuery) -> None:
    async with SessionFactory() as session:
        teacher = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
        if teacher is None or not teacher.is_teacher:
            await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
            return
        try:
            course_id = int(callback.data.split(":", 1)[1])
            courses = await list_teacher_courses(session, teacher.id)
            course = next((item for item in courses if item.id == course_id), None)
            if course is None:
                raise PermissionError("این کلاس به شما اختصاص داده نشده است.")
        except (ValueError, PermissionError) as exc:
            await callback.answer(str(exc), show_alert=True)
            return
        count = max(1, min(int(course.sessions or 1), 60))
        buttons = [[InlineKeyboardButton(text=f"جلسه {n}", callback_data=f"teacher_att_session:{course_id}:{n}") for n in range(start, min(start + 4, count + 1))] for start in range(1, count + 1, 4)]
    if callback.message:
        await callback.message.answer(f"کلاس: {course.title}\\nشماره جلسه را انتخاب کنید:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@router.callback_query(F.data.startswith("teacher_att_session:"))
async def teacher_attendance_session(callback: CallbackQuery) -> None:
    try:
        parts = callback.data.split(":")
        course_id, session_no = int(parts[1]), int(parts[2])
        page = int(parts[3]) if len(parts) == 4 else 1
        if page < 1:
            raise ValueError
    except (ValueError, IndexError):
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return
    async with SessionFactory() as session:
        teacher = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
        if teacher is None or not teacher.is_teacher:
            await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
            return
        courses = await list_teacher_courses(session, teacher.id)
        course = next((item for item in courses if item.id == course_id), None)
        if course is None or session_no < 1 or (course.sessions and session_no > course.sessions):
            await callback.answer("کلاس یا شماره جلسه معتبر نیست.", show_alert=True)
            return
        report = await get_course_attendance_report(session, course_id)
    if not report["students"]:
        await callback.answer("برای این کلاس زبان‌آموز ثبت‌نام‌شده‌ای وجود ندارد.", show_alert=True)
        return
    page_size = 20
    total_pages = max(1, (len(report["students"]) + page_size - 1) // page_size)
    if page > total_pages:
        await callback.answer("این صفحه وجود ندارد.", show_alert=True)
        return
    students = report["students"][(page - 1) * page_size:page * page_size]
    buttons = []
    for student in students:
        label = student["full_name"][:24]
        buttons.append([
            InlineKeyboardButton(text=f"✅ {label}", callback_data=f"teacher_att_mark:{student['enrollment_id']}:{session_no}:1"),
            InlineKeyboardButton(text=f"❌ {label}", callback_data=f"teacher_att_mark:{student['enrollment_id']}:{session_no}:0"),
        ])
    navigation = []
    if page > 1:
        navigation.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"teacher_att_session:{course_id}:{session_no}:{page - 1}"))
    if page < total_pages:
        navigation.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"teacher_att_session:{course_id}:{session_no}:{page + 1}"))
    if navigation:
        buttons.append(navigation)
    if callback.message:
        await callback.message.answer(
            f"ثبت حضور و غیاب جلسه {session_no} | {report['course_title']}\\n"
            f"زبان‌آموزان: {len(report['students'])} | صفحه {page} از {total_pages}\\n"
            "برای هر زبان‌آموز حاضر یا غایب را انتخاب کنید:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("teacher_att_mark:"))
async def teacher_attendance_mark(callback: CallbackQuery) -> None:
    try:
        _, enrollment_raw, session_raw, status_raw = callback.data.split(":")
        enrollment_id, session_no, attended = int(enrollment_raw), int(session_raw), status_raw == "1"
    except (ValueError, TypeError):
        await callback.answer("درخواست نامعتبر است.", show_alert=True)
        return
    async with SessionFactory() as session:
        teacher = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
        if teacher is None or not teacher.is_teacher:
            await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
            return
        try:
            record, previous = await mark_attendance(session, enrollment_id, session_no, attended, teacher.id)
        except (ValueError, LookupError, PermissionError) as exc:
            await callback.answer(str(exc), show_alert=True)
            return
    label = "حاضر" if attended else "غایب"
    if callback.message:
        await callback.message.answer(f"وضعیت زبان‌آموز برای جلسه {session_no} ثبت شد: {label}.")
    await callback.answer("ثبت شد")


@router.callback_query(F.data == "teacher_att_noop")
async def teacher_attendance_noop(callback: CallbackQuery) -> None:
    await callback.answer("برای کلاس‌های بزرگ، تقسیم فهرست در نسخه بعدی اضافه می‌شود.", show_alert=True)


@router.message(Command("support"))
async def support_panel(message: Message) -> None:
    if await _support_user(message.from_user.id) is None:
        await message.answer("دسترسی پنل پشتیبانی برای این حساب فعال نیست.")
        return
    await message.answer("📞 پنل پشتیبانی کندو", reply_markup=support_dashboard_keyboard())


@router.callback_query(F.data.startswith("support_dashboard:"))
async def support_dashboard_action(callback: CallbackQuery) -> None:
    if await _support_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    if callback.message:
        if action == "absence":
            async with SessionFactory() as session:
                rows = await list_pending_absence_followups(session, limit=50)
            if not rows:
                await callback.message.answer("مورد غیبتِ در انتظار پیگیری وجود ندارد.")
            else:
                lines = ["غیبت‌های در انتظار پیگیری:"]
                buttons = []
                for case, session_no, enrollment_id, full_name, mobile, course_title, telegram_id in rows:
                    lines.append(f"پیگیری #{case.id} | {full_name} | جلسه {session_no} | {course_title}")
                    lines.append(f"برای ثبت نتیجه تماس، دکمه زیر را بزنید.")
                    buttons.append([InlineKeyboardButton(text=f"📝 ثبت نتیجه پیگیری #{case.id}", callback_data=f"support_absence_note:{case.id}")])
                await callback.message.answer("\n\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
        elif action == "enrollments":
            await _send_pending_enrollments(callback.message, support_readonly=True)
        elif action == "tasks":
            await _send_staff_tasks(callback.message, (await _current_user_id(callback.from_user.id)), "support")
        else:
            await callback.answer("گزینه ناشناخته است.", show_alert=True)
            return
    await callback.answer()


@router.callback_query(F.data.startswith("support_absence_note:"))
async def support_absence_note_start(callback: CallbackQuery, state: FSMContext) -> None:
    if await _support_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        followup_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("شناسه پیگیری نامعتبر است.", show_alert=True)
        return
    await state.clear()
    await state.update_data(absence_followup_id=followup_id)
    await state.set_state(AbsenceFollowUpStates.contact_note)
    if callback.message:
        await callback.message.answer(f"نتیجه تماس برای پرونده #{followup_id} را بنویسید. برای انصراف از دکمهٔ «لغو» استفاده کنید.")
    await callback.answer()


@router.message(AbsenceFollowUpStates.contact_note)
async def support_absence_note_save(message: Message, state: FSMContext) -> None:
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("ثبت نتیجه پیگیری لغو شد.")
        return
    support_user = await _support_user(message.from_user.id)
    if support_user is None:
        await state.clear()
        await message.answer("دسترسی غیرمجاز است.")
        return
    data = await state.get_data()
    try:
        async with SessionFactory() as session:
            case = await mark_absence_contacted(
                session, int(data["absence_followup_id"]), support_user.id, message.text or ""
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"ثبت نتیجه انجام نشد: {exc}")
        return
    await state.clear()
    await message.answer(f"نتیجه پیگیری پرونده #{case.id} ثبت شد.")


@router.callback_query(F.data.startswith("support_enrollments_page:"))
async def support_enrollments_page(callback: CallbackQuery) -> None:
    if await _support_user(callback.from_user.id) is None:
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    try:
        page = int(callback.data.split(":", 1)[1])
        if page < 1:
            raise ValueError
    except ValueError:
        await callback.answer("شماره صفحه نامعتبر است.", show_alert=True)
        return
    if callback.message:
        await _send_pending_enrollments(callback.message, page=page, support_readonly=True)
    await callback.answer()


async def _send_staff_tasks(target, user_id: int, category: str) -> None:
    async with SessionFactory() as session:
        tasks = await list_staff_tasks(session, user_id=user_id, category=category)
    label = "وظایف پشتیبانی" if category == "support" else "وظایف شبکه‌های اجتماعی"
    if not tasks:
        await target.answer(f"در حال حاضر وظیفه فعالی در بخش {label} برای شما ثبت نشده است.")
        return
    lines = [f"🗂 {label}"]
    for task in tasks:
        due = task.due_at.strftime("%Y-%m-%d") if task.due_at else "بدون سررسید"
        lines.append(
            f"#{task.id} | {task.title}\n{task.description}\n"
            f"وضعیت: {task.status} | سررسید: {due}\n"
            f"شروع: /task_start {task.id} | تکمیل: /task_done {task.id} | نتیجه"
        )
    await target.answer("\n\n".join(lines))


@router.message(Command("social_media_access"))
async def admin_social_media_access(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("این عملیات فقط برای مدیر مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3 or parts[2] not in {"on", "off"}:
        await message.answer("قالب: /social_media_access <شناسه تلگرام> <on|off>")
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        async with SessionFactory() as session:
            user = await set_social_media_access(
                session, telegram_id=int(parts[1].translate(digits)),
                enabled=parts[2] == "on", actor_user_id=admin.id,
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"تغییر دسترسی انجام نشد: {exc}")
        return
    await message.answer(f"دسترسی وظایف شبکه‌های اجتماعی برای کاربر {user.telegram_id}: {'فعال' if user.is_social_media else 'غیرفعال'}")


@router.message(Command("staff_task"))
async def admin_create_staff_task(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("ایجاد وظیفه فقط برای مدیر مجاز است.")
        return
    chunks = (message.text or "").split("|", maxsplit=2)
    head = chunks[0].split()
    if len(head) != 3 or len(chunks) != 3:
        await message.answer(
            "قالب: /staff_task <support|social_media> <شناسه تلگرام مسئول> | <عنوان> | <شرح وظیفه>"
        )
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        async with SessionFactory() as session:
            task = await create_staff_task(
                session, category=head[1], assigned_telegram_id=int(head[2].translate(digits)),
                title=chunks[1], description=chunks[2], actor_user_id=admin.id,
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"وظیفه ایجاد نشد: {exc}")
        return
    await message.answer(f"وظیفه #{task.id} در بخش {'پشتیبانی' if task.category == 'support' else 'شبکه‌های اجتماعی'} ثبت و به مسئول مربوطه اعلان شد.")


@router.message(Command("staff_tasks"))
async def admin_staff_tasks(message: Message) -> None:
    admin = await _admin_user(message.from_user.id)
    if admin is None:
        await message.answer("فهرست وظایف کارکنان فقط برای مدیر مجاز است.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or parts[1] not in {"support", "social_media"}:
        await message.answer("قالب: /staff_tasks <support|social_media>")
        return
    async with SessionFactory() as session:
        rows = await list_all_staff_tasks(
            session, actor_user_id=admin.id, category=parts[1], limit=50
        )
    label = "پشتیبانی" if parts[1] == "support" else "شبکه‌های اجتماعی"
    if not rows:
        await message.answer(f"وظیفه‌ای در بخش {label} ثبت نشده است.")
        return
    lines = [f"وظایف بخش {label}:"]
    for task, telegram_id in rows:
        lines.append(
            f"#{task.id} | مسئول: {telegram_id} | وضعیت: {task.status}\n"
            f"{task.title}\n{task.description}"
        )
    await message.answer("\n\n".join(lines))


@router.message(Command("task_start"))
async def staff_task_start(message: Message) -> None:
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("قالب: /task_start <شناسه وظیفه>")
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        async with SessionFactory() as session:
            user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
            if user is None:
                raise LookupError("ابتدا از دکمهٔ «شروع» استفاده کنید.")
            task = await update_staff_task_status(
                session, task_id=int(parts[1].translate(digits)),
                actor_user_id=user.id, status="in_progress",
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"وضعیت وظیفه تغییر نکرد: {exc}")
        return
    await message.answer(f"وظیفه #{task.id} به وضعیت «در حال انجام» تغییر کرد.")


@router.message(Command("task_done"))
async def staff_task_done(message: Message) -> None:
    chunks = (message.text or "").split("|", maxsplit=1)
    head = chunks[0].split()
    if len(head) != 2 or len(chunks) != 2:
        await message.answer("قالب: /task_done <شناسه وظیفه> | <نتیجه یا توضیح انجام کار>")
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        async with SessionFactory() as session:
            user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
            if user is None:
                raise LookupError("ابتدا از دکمهٔ «شروع» استفاده کنید.")
            task = await update_staff_task_status(
                session, task_id=int(head[1].translate(digits)),
                actor_user_id=user.id, status="completed", completion_note=chunks[1],
            )
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"تکمیل وظیفه انجام نشد: {exc}")
        return
    await message.answer(f"وظیفه #{task.id} تکمیل شد و نتیجه ثبت شد.")


async def _current_user_id(telegram_id: int) -> int:
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        if user is None:
            raise LookupError("ابتدا از دکمهٔ «شروع» استفاده کنید.")
        return user.id


@router.message(Command("social_media"))
async def social_media_panel(message: Message) -> None:
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
    if user is None or not (user.is_admin or user.is_social_media):
        await message.answer("دسترسی پنل شبکه‌های اجتماعی برای این حساب فعال نیست.")
        return
    await message.answer("📣 پنل مستقل شبکه‌های اجتماعی کندو", reply_markup=social_media_dashboard_keyboard())


@router.callback_query(F.data.startswith("social_media_dashboard:"))
async def social_media_dashboard_action(callback: CallbackQuery) -> None:
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.telegram_id == callback.from_user.id))
    if user is None or not (user.is_admin or user.is_social_media):
        await callback.answer("دسترسی غیرمجاز است.", show_alert=True)
        return
    action = callback.data.split(":", 1)[1]
    if action == "tasks" and callback.message:
        await _send_staff_tasks(callback.message, user.id, "social_media")
    elif action != "tasks":
        await callback.answer("گزینه ناشناخته است.", show_alert=True)
        return
    await callback.answer()


@router.message(Command("teacher_report"))
async def teacher_weekly_report(message: Message) -> None:
    if not await membership_ok(message.bot, message.from_user.id):
        await message.answer("برای ثبت گزارش ابتدا عضویت کانال را تأیید کنید.")
        return
    chunks = (message.text or "").split("|")
    head = chunks[0].split()
    if len(head) != 6 or len(chunks) < 2:
        await message.answer(
            "قالب گزارش هفتگی:\n/teacher_report <شناسه دوره> <تاریخ شروع هفته YYYY-MM-DD> <جلسات> <حاضر> <غایب> | <مباحث تدریس‌شده> | <چالش‌ها>\n"
            "نمونه: /teacher_report 4 2026-12-21 3 25 2 | Unit 5 و مکالمه خرید | نیاز به تمرین بیشتر"
        )
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        course_id = int(head[1].translate(digits))
        week_start = date.fromisoformat(head[2])
        counts = [int(x.translate(digits)) for x in head[3:6]]
        async with SessionFactory() as session:
            user = await session.scalar(select(User).where(User.telegram_id == message.from_user.id))
            if user is None:
                await message.answer("ابتدا از دکمهٔ «شروع» استفاده کنید.")
                return
            report = await submit_weekly_report(session, teacher_user_id=user.id, course_id=course_id,
                week_start=week_start, sessions_held=counts[0], present_count=counts[1],
                absent_count=counts[2], topics=chunks[1].strip(),
                issues=chunks[2].strip() if len(chunks) > 2 else "")
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"گزارش ثبت نشد: {exc}")
        return
    await message.answer(f"گزارش هفتگی #{report.id} برای دوره #{course_id} ثبت شد.\nهفته آغازشده از: {week_start.isoformat()}")


@router.message(Command("teacher_reports"))
async def admin_teacher_reports(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به گزارش مدرسان مجاز نیست.")
        return
    async with SessionFactory() as session:
        rows = await list_weekly_reports(session, limit=30)
    if not rows:
        await message.answer("گزارش هفتگی مدرسان هنوز ثبت نشده است.")
        return
    lines = ["گزارش‌های هفتگی مدرسان (۳۰ مورد اخیر):"]
    for report, telegram_id, course_title in rows:
        lines.append(
            f"گزارش #{report.id} | مدرس: {telegram_id} | دوره: {course_title}\n"
            f"هفته: {report.week_start} | جلسات: {report.sessions_held} | حاضر: {report.present_count} | غایب: {report.absent_count}\n"
            f"مباحث: {report.topics}\nچالش‌ها: {report.issues or 'ثبت نشده'}"
        )
    await message.answer("\n\n".join(lines))


@router.message(Command("absence_followups"))
async def admin_absence_followups(message: Message) -> None:
    if await _admin_user(message.from_user.id) is None:
        await message.answer("دسترسی به پیگیری غیبت‌ها مجاز نیست.")
        return
    async with SessionFactory() as session:
        rows = await list_pending_absence_followups(session, limit=50)
    if not rows:
        await message.answer("مورد غیبتِ در انتظار پیگیری وجود ندارد.")
        return
    lines = ["غیبت‌های در انتظار پیگیری پشتیبان:"]
    for case, session_no, enrollment_id, full_name, mobile, course_title, telegram_id in rows:
        lines.append(f"پیگیری #{case.id} | ثبت‌نام #{enrollment_id} | جلسه {session_no}\n"
                     f"زبان‌آموز: {full_name} | موبایل: {mobile}\n"
                     f"دوره: {course_title} | تلگرام: {telegram_id or 'متصل نیست'}\n"
                     f"ثبت پیگیری: /absence_contacted {case.id} | توضیح تماس")
    await message.answer("\n\n".join(lines))


@router.message(Command("absence_contacted"))
async def admin_absence_contacted(message: Message) -> None:
    admin = await _support_user(message.from_user.id)
    if admin is None:
        await message.answer("دسترسی به ثبت پیگیری غیبت مجاز نیست.")
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("قالب: /absence_contacted <شناسه پیگیری> <نتیجه تماس>")
        return
    try:
        digits = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        async with SessionFactory() as session:
            case = await mark_absence_contacted(session, int(parts[1].translate(digits)), admin.id, parts[2])
    except (ValueError, LookupError, PermissionError) as exc:
        await message.answer(f"ثبت پیگیری انجام نشد: {exc}")
        return
    await message.answer(f"پیگیری غیبت #{case.id} ثبت شد.")
