"""Admin-issued course invoices, separate from independent product orders."""
from datetime import datetime, timezone
from secrets import token_hex

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, CourseOffering, Enrollment, Invoice, StudentProfile, User
from app.services.notification_outbox import stage_notification


def _invoice_number() -> str:
    return f"INV-{datetime.now(timezone.utc):%Y%m%d}-{token_hex(4).upper()}"


async def issue_course_invoice(
    session: AsyncSession, *, enrollment_id: int, actor_user_id: int,
) -> Invoice:
    """Issue one course invoice for a confirmed/completed enrollment; idempotent by enrollment."""
    actor = await session.get(User, actor_user_id)
    if actor is None or not actor.is_admin:
        raise PermissionError("صدور فاکتور دوره فقط برای مدیر مجاز است.")
    enrollment = await session.scalar(
        select(Enrollment).where(Enrollment.id == enrollment_id).with_for_update()
    )
    if enrollment is None:
        raise LookupError("Enrollment not found")
    if enrollment.status not in {"confirmed", "completed"}:
        raise ValueError("ابتدا باید ثبت‌نام توسط مدیر تأیید شود.")
    existing = await session.scalar(
        select(Invoice).where(Invoice.enrollment_id == enrollment.id)
    )
    if existing is not None:
        return existing
    course = await session.get(CourseOffering, enrollment.course_offering_id)
    if course is None:
        raise LookupError("Course not found")
    if course.price_irr < 0:
        raise ValueError("Course price cannot be negative")
    invoice = Invoice(
        invoice_number=_invoice_number(), enrollment_id=enrollment.id,
        amount_irr=int(course.price_irr),
    )
    session.add(invoice)
    await session.flush()
    owner = await session.scalar(
        select(StudentProfile.user_id).where(StudentProfile.id == enrollment.student_id)
    )
    telegram_id = await session.scalar(select(User.telegram_id).where(User.id == owner)) if owner else None
    session.add(AuditLog(
        actor_user_id=actor_user_id, action="course_invoice_issued",
        entity_type="invoice", entity_id=str(invoice.id),
        details_json={"enrollment_id": enrollment.id, "amount_irr": int(invoice.amount_irr)},
    ))
    if telegram_id:
        stage_notification(
            session, dedupe_key=f"course-invoice:{invoice.id}:issued",
            recipient_telegram_id=int(telegram_id),
            message_text=(
                f"فاکتور شهریه دوره شما صادر شد.\nشماره فاکتور: {invoice.invoice_number}\n"
                + (f"مبلغ: {int(invoice.amount_irr):,} ریال\nبرای ثبت پرداخت: /pay_invoice {invoice.invoice_number} {int(invoice.amount_irr)}"
                   if invoice.amount_irr > 0 else "این دوره رایگان است و نیازی به پرداخت ندارد.")
            ),
        )
    await session.commit()
    await session.refresh(invoice)
    return invoice
