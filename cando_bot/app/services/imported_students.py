"""Admin-reviewed linking of legacy imported students to existing Telegram users."""
import re
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, ImportedStudent, StudentProfile, User
from app.services.registration import normalize_digits


async def list_unlinked_imported_students(
    session: AsyncSession, *, page: int = 1, page_size: int = 10
) -> dict:
    if page < 1 or not 1 <= page_size <= 50:
        raise ValueError("page must be >= 1 and page_size must be between 1 and 50")
    base = select(ImportedStudent).where(ImportedStudent.linked_user_id.is_(None))
    total = int((await session.scalar(
        select(func.count(ImportedStudent.id)).where(ImportedStudent.linked_user_id.is_(None))
    )) or 0)
    rows = (await session.scalars(
        base.order_by(ImportedStudent.id.asc())
        .limit(page_size).offset((page - 1) * page_size)
    )).all()
    return {
        "rows": list(rows),
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


async def link_imported_student(
    session: AsyncSession, *, imported_student_id: int, telegram_id: int,
    actor_user_id: int,
) -> tuple[ImportedStudent, StudentProfile]:
    """Create one StudentProfile only after an administrator explicitly links a Telegram account."""
    actor = await session.get(User, actor_user_id)
    if actor is None or not actor.is_admin:
        raise PermissionError("اتصال پرونده واردشده فقط برای مدیر مجاز است.")

    item = await session.scalar(
        select(ImportedStudent)
        .where(ImportedStudent.id == imported_student_id)
        .with_for_update()
    )
    if item is None:
        raise LookupError("Imported student not found")
    if item.linked_user_id is not None:
        raise ValueError("این پرونده قبلاً به حساب تلگرام متصل شده است.")

    user = await session.scalar(
        select(User).where(User.telegram_id == telegram_id).with_for_update()
    )
    if user is None:
        raise LookupError("کاربر تلگرام پیدا نشد؛ کاربر باید ابتدا /start را اجرا کند.")
    if await session.scalar(select(StudentProfile.id).where(StudentProfile.user_id == user.id)):
        raise ValueError("این حساب تلگرام از قبل پرونده زبان‌آموز دارد.")
    if await session.scalar(select(ImportedStudent.id).where(
        ImportedStudent.linked_user_id == user.id
    )):
        raise ValueError("این حساب قبلاً به یک پرونده واردشده دیگر متصل شده است.")

    full_name = (item.full_name or "").strip()
    if not 3 <= len(full_name) <= 250:
        raise ValueError("نام پرونده واردشده معتبر یا کامل نیست.")
    mobile = re.sub(r"[\s\-()]", "", normalize_digits(item.student_mobile or ""))
    if not re.fullmatch(r"09\d{9}", mobile):
        raise ValueError("شماره همراه پرونده واردشده معتبر نیست؛ ابتدا منبع را اصلاح و دوباره وارد کنید.")

    national_code = normalize_digits((item.national_code or "").strip()) or None
    if national_code and not re.fullmatch(r"\d{10}", national_code):
        raise ValueError("کد ملی پرونده واردشده معتبر نیست؛ ابتدا منبع را اصلاح و دوباره وارد کنید.")
    if national_code:
        existing_profile_id = await session.scalar(
            select(StudentProfile.id).where(StudentProfile.national_code == national_code)
        )
        if existing_profile_id is not None:
            raise ValueError(
                f"این کد ملی از قبل در پرونده #{existing_profile_id} ثبت شده است؛ اتصال خودکار متوقف شد."
            )

    father_mobile = re.sub(r"[\s\-()]", "", normalize_digits(item.father_mobile or ""))
    if not re.fullmatch(r"09\d{9}", father_mobile):
        father_mobile = None

    profile = StudentProfile(
        user_id=user.id,
        full_name=full_name,
        mobile=mobile,
        national_code=national_code,
        father_mobile=father_mobile,
        birth_date=(item.birth_date or "").strip() or None,
    )
    session.add(profile)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ValueError(
            "این کد ملی یا حساب کاربری هم‌زمان در پروندهٔ دیگری ثبت شده است؛ اتصال انجام نشد."
        ) from exc

    item.linked_user_id = user.id
    item.linked_by_user_id = actor_user_id
    item.linked_at = datetime.now(timezone.utc)
    session.add(AuditLog(
        actor_user_id=actor_user_id,
        action="imported_student_linked",
        entity_type="imported_student",
        entity_id=str(item.id),
        details_json={
            "student_profile_id": profile.id,
            "telegram_user_id": user.id,
            "source_file": item.source_file,
            "source_sheet": item.source_sheet,
            "source_row_number": item.source_row_number,
        },
    ))
    await session.commit()
    await session.refresh(item)
    await session.refresh(profile)
    return item, profile
