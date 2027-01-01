from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def main_menu(
    is_admin: bool = False,
    is_teacher: bool = False,
    is_support: bool = False,
    is_social_media: bool = False,
) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="📚 مشاهده دوره‌ها", callback_data="main_menu:courses"),
         InlineKeyboardButton(text="🛍 محصولات مستقل", callback_data="main_menu:products")],
        [InlineKeyboardButton(text="📝 ثبت‌نام", callback_data="main_menu:registration"),
         InlineKeyboardButton(text="🎯 تعیین سطح", callback_data="main_menu:placement")],
        [InlineKeyboardButton(text="🎓 دوره‌های پیشنهادی من", callback_data="main_menu:recommended")],
        [InlineKeyboardButton(text="💳 وضعیت مالی", callback_data="main_menu:finance"),
         InlineKeyboardButton(text="🎧 محتوای آموزشی من", callback_data="main_menu:learning")],
        [InlineKeyboardButton(text="🧠 ابزارهای زبان", callback_data="main_menu:language"),
         InlineKeyboardButton(text="🎮 بازی و سرگرمی", callback_data="main_menu:games")],
        [InlineKeyboardButton(text="ℹ️ درباره کندو", callback_data="main_menu:about"),
         InlineKeyboardButton(text="☎️ ارتباط با پشتیبانی", callback_data="main_menu:support")],
    ]
    if is_teacher:
        rows.append([InlineKeyboardButton(text="🧑‍🏫 پنل مدرس", callback_data="main_menu:teacher")])
    if is_support:
        rows.append([InlineKeyboardButton(text="📞 پنل پشتیبانی", callback_data="main_menu:support_panel")])
    if is_social_media:
        rows.append([InlineKeyboardButton(text="📣 پنل شبکه‌های اجتماعی", callback_data="main_menu:social_media")])
    if is_admin:
        rows.append([InlineKeyboardButton(text="🛠 منوی مدیریت", callback_data="main_menu:admin")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def channel_keyboard(url: str | None = None) -> InlineKeyboardMarkup:
    rows = []
    if url:
        rows.append([InlineKeyboardButton(text="عضویت در کانال", url=url)])
    rows.append([InlineKeyboardButton(text="بررسی عضویت", callback_data="check_membership")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def course_pagination_keyboard(page: int, total: int, page_size: int = 10) -> InlineKeyboardMarkup | None:
    pages = max(1, (total + page_size - 1) // page_size)
    buttons = []
    if page > 1:
        buttons.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"courses:{page - 1}"))
    buttons.append(InlineKeyboardButton(text=f"{page} از {pages}", callback_data="courses:noop"))
    if page < pages:
        buttons.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"courses:{page + 1}"))
    return InlineKeyboardMarkup(inline_keyboard=[buttons]) if buttons else None


def registration_courses_keyboard(offerings, page: int, total: int, page_size: int = 10) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=f"{item.title[:45]} · {item.sessions} جلسه",
            callback_data=f"register_course:{item.id}",
        )]
        for item in offerings
    ]
    pages = max(1, (total + page_size - 1) // page_size)
    navigation = []
    if page > 1:
        navigation.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"register_page:{page - 1}"))
    navigation.append(InlineKeyboardButton(text=f"{page} از {pages}", callback_data="register_page:noop"))
    if page < pages:
        navigation.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"register_page:{page + 1}"))
    if navigation:
        rows.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_enrollments_keyboard(rows, page: int, total: int, page_size: int = 10) -> InlineKeyboardMarkup:
    keyboard = []
    for row in rows:
        enrollment = row[0]
        keyboard.append([
            InlineKeyboardButton(
                text=f"تأیید #{enrollment.id}",
                callback_data=f"admin_enrollment:confirmed:{enrollment.id}:{page}",
            ),
            InlineKeyboardButton(
                text=f"رد #{enrollment.id}",
                callback_data=f"admin_enrollment:cancelled:{enrollment.id}:{page}",
            ),
        ])
    pages = max(1, (total + page_size - 1) // page_size)
    navigation = []
    if page > 1:
        navigation.append(InlineKeyboardButton(
            text="⬅️ قبلی", callback_data=f"admin_enrollments_page:{page - 1}"
        ))
    navigation.append(InlineKeyboardButton(
        text=f"{page} از {pages}", callback_data="admin_enrollments_page:noop"
    ))
    if page < pages:
        navigation.append(InlineKeyboardButton(
            text="بعدی ➡️", callback_data=f"admin_enrollments_page:{page + 1}"
        ))
    if navigation:
        keyboard.append(navigation)
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def admin_students_pagination_keyboard(page: int, total: int, page_size: int = 10) -> InlineKeyboardMarkup | None:
    pages = max(1, (total + page_size - 1) // page_size)
    buttons = []
    if page > 1:
        buttons.append(InlineKeyboardButton(text="⬅️ قبلی", callback_data=f"admin_students_page:{page - 1}"))
    buttons.append(InlineKeyboardButton(text=f"{page} از {pages}", callback_data="admin_students_page:noop"))
    if page < pages:
        buttons.append(InlineKeyboardButton(text="بعدی ➡️", callback_data=f"admin_students_page:{page + 1}"))
    return InlineKeyboardMarkup(inline_keyboard=[buttons]) if buttons else None


def admin_dashboard_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="👥 جست‌وجوی هنرجو", callback_data="admin_dashboard:students"),
            InlineKeyboardButton(text="📝 درخواست‌های ثبت‌نام", callback_data="admin_dashboard:enrollments"),
        ],
        [
            InlineKeyboardButton(text="📊 گزارش مدیریتی", callback_data="admin_dashboard:management"),
            InlineKeyboardButton(text="💰 گزارش مالی", callback_data="admin_dashboard:finance"),
        ],
        [
            InlineKeyboardButton(text="📉 بدهکاران", callback_data="admin_dashboard:debtors"),
            InlineKeyboardButton(text="🎯 تعیین سطح", callback_data="admin_dashboard:placement"),
        ],
        [
            InlineKeyboardButton(text="🧑‍🏫 گزارش مدرسان", callback_data="admin_dashboard:teachers"),
            InlineKeyboardButton(text="📞 پیگیری غیبت‌ها", callback_data="admin_dashboard:absence"),
        ],
        [
            InlineKeyboardButton(text="🛍 پرداخت محصولات", callback_data="admin_dashboard:product_payments"),
            InlineKeyboardButton(text="📅 گزارش حضور و غیاب", callback_data="admin_dashboard:attendance"),
        ],
        [InlineKeyboardButton(text="📣 ارسال پیام همگانی و کانال‌ها", callback_data="admin_dashboard:broadcast")],
        [InlineKeyboardButton(text="🎬 مدیریت رسانه و محتوای آموزشی", callback_data="admin_dashboard:media")],
    ])


def teacher_dashboard_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📚 دوره‌ها و فهرست زبان‌آموزان", callback_data="teacher_dashboard:courses")],
        [InlineKeyboardButton(text="📅 ثبت حضور و غیاب کلاس", callback_data="teacher_dashboard:attendance")],
        [InlineKeyboardButton(text="📝 ثبت گزارش هفتگی", callback_data="teacher_dashboard:report")],
    ])


def support_dashboard_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📞 غیبت‌های نیازمند پیگیری", callback_data="support_dashboard:absence")],
        [InlineKeyboardButton(text="📋 درخواست‌های ثبت‌نام", callback_data="support_dashboard:enrollments")],
        [InlineKeyboardButton(text="🗂 وظایف اختصاصی پشتیبانی", callback_data="support_dashboard:tasks")],
    ])


def social_media_dashboard_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📣 وظایف شبکه‌های اجتماعی", callback_data="social_media_dashboard:tasks")],
    ])
