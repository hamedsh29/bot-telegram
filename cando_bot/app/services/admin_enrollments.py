from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, CourseOffering, Enrollment, StudentProfile, User
from app.services.notification_outbox import stage_notification

ALLOWED_DECISIONS = {"confirmed", "cancelled"}


def build_pending_enrollments_query(page: int = 1, page_size: int = 10):
    if page < 1 or page_size < 1 or page_size > 50:
        raise ValueError("page must be >= 1 and page_size must be between 1 and 50")
    return (
        select(
            Enrollment,
            StudentProfile.full_name,
            StudentProfile.mobile,
            CourseOffering.title,
            CourseOffering.price_irr,
            User.telegram_id,
        )
        .join(StudentProfile, Enrollment.student_id == StudentProfile.id)
        .join(CourseOffering, Enrollment.course_offering_id == CourseOffering.id)
        .join(User, StudentProfile.user_id == User.id)
        .where(Enrollment.status == "pending")
        .order_by(Enrollment.registered_at.asc(), Enrollment.id.asc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )


async def get_pending_enrollments(
    session: AsyncSession, page: int = 1, page_size: int = 10
):
    statement = build_pending_enrollments_query(page, page_size)
    rows = (await session.execute(statement)).all()
    total = await session.scalar(
        select(func.count(Enrollment.id)).where(Enrollment.status == "pending")
    )
    return rows, int(total or 0)


async def decide_enrollment(
    session: AsyncSession, enrollment_id: int, decision: str, actor_user_id: int
):
    if decision not in ALLOWED_DECISIONS:
        raise ValueError("Unsupported enrollment decision")
    actor = await session.get(User, actor_user_id)
    if actor is None or not actor.is_admin:
        raise PermissionError("فقط مدیر می‌تواند درخواست ثبت‌نام را تأیید یا رد کند.")
    enrollment = await session.scalar(
        select(Enrollment).where(Enrollment.id == enrollment_id).with_for_update()
    )
    if enrollment is None:
        raise LookupError("Enrollment not found")
    if enrollment.status != "pending":
        raise ValueError("Enrollment is no longer pending")

    enrollment.status = decision
    session.add(AuditLog(
        actor_user_id=actor_user_id,
        action=f"enrollment_{decision}",
        entity_type="enrollment",
        entity_id=str(enrollment.id),
        details_json={"previous_status": "pending", "new_status": decision},
    ))
    await session.flush()
    telegram_id = await session.scalar(
        select(User.telegram_id)
        .join(StudentProfile, StudentProfile.user_id == User.id)
        .where(StudentProfile.id == enrollment.student_id)
    )
    if telegram_id:
        label = "تأیید شد" if decision == "confirmed" else "رد شد"
        notice = (
            f"وضعیت درخواست ثبت‌نام شماره {enrollment.id}: {label}.\n"
            + ("واحد آموزش برای ادامه مراحل با شما هماهنگ خواهد کرد." if decision == "confirmed"
               else "برای اطلاع از علت و پیگیری، با پشتیبانی کندو تماس بگیرید.")
        )
        stage_notification(
            session, dedupe_key=f"enrollment:{enrollment.id}:{decision}",
            recipient_telegram_id=int(telegram_id), message_text=notice,
        )
    await session.commit()
    return enrollment, telegram_id
