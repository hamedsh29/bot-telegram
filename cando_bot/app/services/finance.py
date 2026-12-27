"""Read-only financial summaries. All amounts are stored and returned in IRR."""
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Enrollment, Invoice, Payment, ProductOrder, StudentProfile


async def get_user_financial_summary(session: AsyncSession, user_id: int) -> dict:
    """Summarize every invoice owned by a Telegram user, with or without a student profile.

    Course invoices are linked through Enrollment -> StudentProfile -> User;
    independent-product invoices are linked directly through ProductOrder -> User.
    Only verified payments reduce the outstanding balance.
    """
    invoice_ids_query = (
        select(Invoice.id)
        .outerjoin(Enrollment, Invoice.enrollment_id == Enrollment.id)
        .outerjoin(StudentProfile, Enrollment.student_id == StudentProfile.id)
        .outerjoin(ProductOrder, Invoice.product_order_id == ProductOrder.id)
        .where(or_(StudentProfile.user_id == user_id, ProductOrder.user_id == user_id))
    )
    invoice_total = await session.scalar(
        select(func.coalesce(func.sum(Invoice.amount_irr), 0)).where(
            Invoice.id.in_(invoice_ids_query)
        )
    )
    verified = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
            Payment.invoice_id.in_(invoice_ids_query), Payment.status == "verified"
        )
    )
    pending = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
            Payment.invoice_id.in_(invoice_ids_query), Payment.status == "pending"
        )
    )
    refunded = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
            Payment.invoice_id.in_(invoice_ids_query), Payment.status == "refunded"
        )
    )
    rejected = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
            Payment.invoice_id.in_(invoice_ids_query), Payment.status == "rejected"
        )
    )
    total = int(invoice_total or 0)
    verified_total = int(verified or 0)
    return {
        "currency": "IRR",
        "invoice_total_irr": total,
        "verified_payments_irr": verified_total,
        "pending_payments_irr": int(pending or 0),
        "refunded_payments_irr": int(refunded or 0),
        "rejected_payments_irr": int(rejected or 0),
        "outstanding_irr": max(0, total - verified_total),
    }


async def get_student_financial_summary(session: AsyncSession, student_id: int) -> dict:
    """Backward-compatible student-scoped wrapper around the user summary."""
    profile = await session.scalar(
        select(StudentProfile).where(StudentProfile.id == student_id)
    )
    if profile is None:
        raise LookupError("Student profile not found")
    return await get_user_financial_summary(session, profile.user_id)
