"""Read and maintain Telegram-linked learner records for authorized staff workflows."""
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, CourseOffering, Enrollment, Invoice, Payment, ProductOrder, StudentProfile, User


async def get_student_record(session: AsyncSession, student_id: int) -> dict:
    profile = await session.scalar(
        select(StudentProfile).where(StudentProfile.id == student_id)
    )
    if profile is None:
        raise LookupError("Student profile not found")

    enrollments = (await session.execute(
        select(Enrollment, CourseOffering)
        .join(CourseOffering, Enrollment.course_offering_id == CourseOffering.id)
        .where(Enrollment.student_id == student_id)
        .order_by(Enrollment.registered_at.desc(), Enrollment.id.desc())
    )).all()
    product_orders = (await session.scalars(
        select(ProductOrder)
        .where(ProductOrder.user_id == profile.user_id)
        .order_by(ProductOrder.created_at.desc(), ProductOrder.id.desc())
    )).all()
    order_ids = [order.id for order in product_orders]
    invoice_filters = [
        Invoice.enrollment_id.in_(
            select(Enrollment.id).where(Enrollment.student_id == student_id)
        )
    ]
    if order_ids:
        invoice_filters.append(Invoice.product_order_id.in_(order_ids))
    invoices = (await session.scalars(
        select(Invoice).where(or_(*invoice_filters))
        .order_by(Invoice.issued_at.desc(), Invoice.id.desc())
    )).all()
    invoice_ids = [invoice.id for invoice in invoices]
    payments = []
    if invoice_ids:
        payments = (await session.scalars(
            select(Payment).where(Payment.invoice_id.in_(invoice_ids))
            .order_by(Payment.created_at.desc(), Payment.id.desc())
        )).all()
    return {
        "profile": profile,
        "enrollments": enrollments,
        "product_orders": list(product_orders),
        "invoices": list(invoices),
        "payments": list(payments),
    }


async def update_student_profile(
    session: AsyncSession,
    student_id: int,
    *,
    full_name: str,
    mobile: str,
    national_code: str | None = None,
    father_mobile: str | None = None,
    notes: str | None = None,
    actor_user_id: int | None = None,
) -> StudentProfile:
    """Update editable learner fields and audit changed field names without storing PII."""
    actor = await session.get(User, actor_user_id) if actor_user_id is not None else None
    if actor is None or not actor.is_admin:
        raise PermissionError("ویرایش پرونده زبان‌آموز فقط برای مدیر مجاز است.")
    profile = await session.scalar(
        select(StudentProfile).where(StudentProfile.id == student_id).with_for_update()
    )
    if profile is None:
        raise LookupError("Student profile not found")

    full_name, mobile = full_name.strip(), mobile.strip()
    national_code = national_code.strip() if national_code else None
    father_mobile = father_mobile.strip() if father_mobile else None
    notes = notes.strip() if notes else None
    if not 3 <= len(full_name) <= 250:
        raise ValueError("full_name must contain 3 to 250 characters")
    if len(mobile) > 20 or not mobile:
        raise ValueError("mobile is required and must be at most 20 characters")
    if national_code and len(national_code) > 20:
        raise ValueError("national_code must be at most 20 characters")
    if father_mobile and len(father_mobile) > 20:
        raise ValueError("father_mobile must be at most 20 characters")

    fields = ("full_name", "mobile", "national_code", "father_mobile", "notes")
    before = {field: getattr(profile, field) for field in fields}
    after = {
        "full_name": full_name,
        "mobile": mobile,
        "national_code": national_code,
        "father_mobile": father_mobile,
        "notes": notes,
    }
    changes = [field for field in fields if before[field] != after[field]]
    for field, value in after.items():
        setattr(profile, field, value)

    if changes:
        session.add(AuditLog(
            actor_user_id=actor_user_id,
            action="student_profile_updated",
            entity_type="student_profile",
            entity_id=str(profile.id),
            details_json={"changed_fields": changes},
        ))
    await session.commit()
    return profile
