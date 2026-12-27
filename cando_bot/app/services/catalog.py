from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CenterProfile, CourseOffering, Department, LearningProduct

DEPARTMENTS = [
    ("کودک", "kids"), ("نوجوانان", "teens"), ("بزرگسالان", "adults"),
    ("IELTS فشرده", "ielts-intensive"), ("Pre-IELTS", "pre-ielts"),
    ("Free Discussion", "free-discussion"), ("Trade & Business", "trade-business"),
    ("TTC", "ttc"), ("Cando discussion", "cando-discussion"), ("تعیین سطح", "placement"),
]

PRODUCTS = [
    ("CandoKids", "کندو کیدز", "course", "آموزش موقعیت‌محور کودکان با بازی، نمایش و نقش‌آفرینی؛ حضوری، آنلاین یا پکیج آموزشی.", 2, 7, False),
    ("CandoTeens", "کندو تینز", "course", "آموزش کاربردی نوجوانان با بازی، فیلم، سفر، گفت‌وگو و تمرین‌های کوتاه روزانه.", 8, 17, False),
    ("CandoLevel", "کندو لِوِل", "course", "آموزش کاربردی بزرگسالان در موقعیت‌های روزمره، سفر، خرید و محیط کار.", 18, None, False),
    ("CandoClub", "کندو کلاب", "course", "تمرین مکالمه موقعیت‌محور با موضوعاتی مانند خرید، رستوران، سفر و مصاحبه شغلی.", None, None, False),
    ("CandoTalk", "کندو تاک", "course", "تمرین مکالمه کاربردی برای افراد پرمشغله با برنامه روزانه کوتاه و بازخورد آموزشی.", None, None, False),
    ("CandoSong", "کندو سانگ", "course", "یادگیری واژگان، شنیدار، تلفظ و اصطلاحات با مجموعه‌ای از آهنگ‌های منتخب؛ مناسب ۱۲ سال به بالا.", 12, None, False),
    ("CandoBusiness", "کندو بیزینس", "course", "انگلیسی تخصصی کسب‌وکار در حوزه مدیریت، فروش، خدمات، فناوری، مهندسی و تجارت بین‌الملل.", None, None, False),
    ("CandoPack", "کندو پک", "product", "پکیج مستقل محتوای شنیداری و دیداری کودک، شامل فلش ۳۲ گیگابایتی؛ فروش، سفارش و پرداخت مستقل.", 2, 7, True),
    ("CandoCursive", "کندو کرسیو", "product", "دوره آفلاین پیوسته‌نویسی حروف انگلیسی با ویدئو، دسترسی دائمی و پشتیبانی.", None, None, True),
    ("CandoTTC", "کندو تی‌تی‌سی", "course", "دوره تربیت مدرس زبان انگلیسی با آموزش روش‌ها، ارزیابی علمی و عملی و اجرای تدریس آزمایشی.", None, None, False),
    ("CandoPro1", "کندو پرو ۱", "course", "دوره پیش‌نیاز آیلتس برای تقویت پایه و آماده‌سازی چهار مهارت اصلی.", None, None, False),
    ("CandoPro2", "کندو پرو ۲", "course", "آمادگی IELTS Academic و General در چهار مهارت با تمرین ساختارمند و تکنیک‌های آزمون.", None, None, False),
]


def build_course_offerings_query(
    page: int = 1, page_size: int = 10, department_id: int | None = None,
):
    """Build a paginated query over operational course rows imported from Excel.

    Brand-level LearningProduct records are deliberately not used here.
    """
    page = max(1, page)
    page_size = min(25, max(1, page_size))
    statement = select(CourseOffering).where(CourseOffering.is_active.is_(True))
    if department_id is not None:
        statement = statement.where(CourseOffering.department_id == department_id)
    return statement.order_by(
        CourseOffering.display_order.asc(),
        CourseOffering.title.asc(),
        CourseOffering.id.asc(),
    ).offset((page - 1) * page_size).limit(page_size)


async def get_course_offerings(
    session: AsyncSession, page: int = 1, page_size: int = 10,
    department_id: int | None = None,
) -> tuple[list[CourseOffering], int]:
    """Return one page of active operational courses and the matching total."""
    page = max(1, page)
    page_size = min(25, max(1, page_size))
    rows = (await session.scalars(build_course_offerings_query(
        page=page, page_size=page_size, department_id=department_id,
    ))).all()
    count_statement = select(func.count(CourseOffering.id)).where(CourseOffering.is_active.is_(True))
    if department_id is not None:
        count_statement = count_statement.where(CourseOffering.department_id == department_id)
    total = await session.scalar(count_statement)
    return list(rows), int(total or 0)


async def seed_catalog(session: AsyncSession) -> None:
    for name, slug in DEPARTMENTS:
        exists = await session.scalar(select(Department).where(Department.slug == slug))
        if not exists:
            session.add(Department(name=name, slug=slug))
    for code, title, kind, description, age_min, age_max, independent in PRODUCTS:
        exists = await session.scalar(select(LearningProduct).where(LearningProduct.code == code))
        if not exists:
            session.add(LearningProduct(
                code=code, title=title, product_type=kind, description=description,
                age_min=age_min, age_max=age_max, is_independent_sale=independent,
                default_price_irr=11_000_000 if code == "CandoPack" else None,
            ))
    center_facts = {
        "name": "مرکز زبان انگلیسی کندو",
        "location": "پارک علم و فناوری دانشگاه سمنان",
        "started_year": "۱۴۰۳",
        "learning_approach": "یادگیری موقعیت‌محور، تجربه زیستی، واقعیت مجازی، محتوای چندرسانه‌ای و پیوند آموزش زبان با فرهنگ بومی",
        "currency": "IRR",
    }
    for key, value in center_facts.items():
        exists = await session.scalar(select(CenterProfile).where(CenterProfile.key == key))
        if not exists:
            session.add(CenterProfile(key=key, value=value))
    await session.commit()
