"""Read-only management and finance reporting. Monetary values are IRR."""
from sqlalchemy import case, func, select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Enrollment, Invoice, Payment, PaymentStatus, PlacementTest, ProductOrder,
    StudentProfile, User,
)


async def get_management_summary(session: AsyncSession) -> dict[str, int]:
    pending_enrollments = await session.scalar(
        select(func.count(Enrollment.id)).where(Enrollment.status == "pending")
    )
    open_placement_tests = await session.scalar(
        select(func.count(PlacementTest.id)).where(
            PlacementTest.status.in_(["requested", "scheduled", "in_progress"])
        )
    )
    verified_paid = (
        select(func.coalesce(func.sum(Payment.amount_irr), 0))
        .where(
            Payment.invoice_id == Invoice.id,
            Payment.status == PaymentStatus.VERIFIED.value,
        )
        .correlate(Invoice)
        .scalar_subquery()
    )
    unpaid_balance = Invoice.amount_irr - verified_paid
    unpaid_invoice_count = await session.scalar(
        select(func.count(Invoice.id)).where(unpaid_balance > 0)
    )
    outstanding_irr = await session.scalar(
        select(func.coalesce(func.sum(unpaid_balance), 0)).where(unpaid_balance > 0)
    )
    pending_payment_count = await session.scalar(
        select(func.count(Payment.id)).where(Payment.status == PaymentStatus.PENDING.value)
    )
    pending_payment_irr = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
            Payment.status == PaymentStatus.PENDING.value
        )
    )
    return {
        "pending_enrollments": int(pending_enrollments or 0),
        "open_placement_tests": int(open_placement_tests or 0),
        "unpaid_invoice_count": int(unpaid_invoice_count or 0),
        "outstanding_irr": int(outstanding_irr or 0),
        "pending_payment_count": int(pending_payment_count or 0),
        "pending_payment_irr": int(pending_payment_irr or 0),
    }


async def get_finance_report(session: AsyncSession) -> dict[str, int]:
    """Return all-time financial totals and outstanding balances by invoice source."""
    async def scalar_int(statement) -> int:
        return int((await session.scalar(statement)) or 0)

    verified = Payment.status == PaymentStatus.VERIFIED.value
    pending = Payment.status == PaymentStatus.PENDING.value
    rejected = Payment.status == PaymentStatus.REJECTED.value
    refunded = Payment.status == PaymentStatus.REFUNDED.value

    verified_per_invoice = (
        select(func.coalesce(func.sum(Payment.amount_irr), 0))
        .where(Payment.invoice_id == Invoice.id, Payment.status == PaymentStatus.VERIFIED.value)
        .correlate(Invoice)
        .scalar_subquery()
    )
    invoice_balance = Invoice.amount_irr - verified_per_invoice
    positive_balance = case((invoice_balance > 0, invoice_balance), else_=0)

    async def invoice_balance_total(source_filter) -> int:
        return await scalar_int(
            select(func.coalesce(func.sum(positive_balance), 0)).select_from(Invoice).where(source_filter)
        )

    async def unpaid_invoice_count(source_filter) -> int:
        return await scalar_int(select(func.count(Invoice.id)).where(source_filter, invoice_balance > 0))

    course_source = Invoice.enrollment_id.is_not(None)
    product_source = Invoice.product_order_id.is_not(None)
    return {
        "course_invoice_count": await scalar_int(select(func.count(Invoice.id)).where(course_source)),
        "course_invoice_total_irr": await scalar_int(select(func.coalesce(func.sum(Invoice.amount_irr), 0)).where(course_source)),
        "course_unpaid_invoice_count": await unpaid_invoice_count(course_source),
        "course_outstanding_irr": await invoice_balance_total(course_source),
        "product_invoice_count": await scalar_int(select(func.count(Invoice.id)).where(product_source)),
        "product_invoice_total_irr": await scalar_int(select(func.coalesce(func.sum(Invoice.amount_irr), 0)).where(product_source)),
        "product_unpaid_invoice_count": await unpaid_invoice_count(product_source),
        "product_outstanding_irr": await invoice_balance_total(product_source),
        "unpaid_invoice_count": await unpaid_invoice_count(True),
        "outstanding_irr": await invoice_balance_total(True),
        "verified_payment_count": await scalar_int(select(func.count(Payment.id)).where(verified)),
        "verified_payment_irr": await scalar_int(select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(verified)),
        "pending_payment_count": await scalar_int(select(func.count(Payment.id)).where(pending)),
        "pending_payment_irr": await scalar_int(select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(pending)),
        "rejected_payment_count": await scalar_int(select(func.count(Payment.id)).where(rejected)),
        "refunded_payment_count": await scalar_int(select(func.count(Payment.id)).where(refunded)),
        "refunded_payment_irr": await scalar_int(select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(refunded)),
        "product_order_count": await scalar_int(select(func.count(ProductOrder.id))),
        "product_order_total_irr": await scalar_int(select(func.coalesce(func.sum(ProductOrder.total_irr), 0))),
    }

async def get_debtors_report(
    session: AsyncSession, *, limit: int = 20, offset: int = 0
) -> dict:
    """List a page of invoices with positive balances; only verified payments reduce debt."""
    course_student = aliased(StudentProfile)
    product_student = aliased(StudentProfile)
    verified_totals = (
        select(Payment.invoice_id.label("invoice_id"),
               func.coalesce(func.sum(Payment.amount_irr), 0).label("verified_irr"))
        .where(Payment.status == PaymentStatus.VERIFIED.value)
        .group_by(Payment.invoice_id).subquery()
    )
    pending_totals = (
        select(Payment.invoice_id.label("invoice_id"),
               func.coalesce(func.sum(Payment.amount_irr), 0).label("pending_irr"))
        .where(Payment.status == PaymentStatus.PENDING.value)
        .group_by(Payment.invoice_id).subquery()
    )
    verified = func.coalesce(verified_totals.c.verified_irr, 0)
    pending = func.coalesce(pending_totals.c.pending_irr, 0)
    balance = Invoice.amount_irr - verified
    owner_name = func.coalesce(course_student.full_name, product_student.full_name, User.first_name, "کاربر")
    owner_mobile = func.coalesce(course_student.mobile, product_student.mobile, "ثبت نشده")
    stmt = (
        select(Invoice, owner_name, owner_mobile, verified, pending, balance)
        .outerjoin(Enrollment, Invoice.enrollment_id == Enrollment.id)
        .outerjoin(course_student, Enrollment.student_id == course_student.id)
        .outerjoin(ProductOrder, Invoice.product_order_id == ProductOrder.id)
        .outerjoin(User, ProductOrder.user_id == User.id)
        .outerjoin(product_student, product_student.user_id == User.id)
        .outerjoin(verified_totals, verified_totals.c.invoice_id == Invoice.id)
        .outerjoin(pending_totals, pending_totals.c.invoice_id == Invoice.id)
        .where(balance > 0)
        .order_by(Invoice.due_at.asc().nulls_last(), Invoice.issued_at.asc(), Invoice.id.asc())
        .limit(max(1, min(int(limit), 100)))
        .offset(max(0, int(offset)))
    )
    rows = (await session.execute(stmt)).all()
    count_stmt = (select(func.count(Invoice.id)).select_from(Invoice)
                  .outerjoin(verified_totals, verified_totals.c.invoice_id == Invoice.id)
                  .where(balance > 0))
    sum_stmt = (select(func.coalesce(func.sum(balance), 0)).select_from(Invoice)
                .outerjoin(verified_totals, verified_totals.c.invoice_id == Invoice.id)
                .where(balance > 0))
    total_count = int((await session.scalar(count_stmt)) or 0)
    total_balance = int((await session.scalar(sum_stmt)) or 0)
    return {
        "invoice_count": total_count, "outstanding_irr": total_balance,
        "limit": max(1, min(int(limit), 100)), "offset": max(0, int(offset)),
        "total_pages": max(1, (total_count + max(1, min(int(limit), 100)) - 1) // max(1, min(int(limit), 100))),
        "rows": [{
            "invoice": row[0], "full_name": row[1], "mobile": row[2],
            "verified_irr": int(row[3] or 0), "pending_irr": int(row[4] or 0),
            "balance_irr": int(row[5] or 0),
        } for row in rows],
    }
