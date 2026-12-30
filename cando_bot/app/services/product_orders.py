"""Independent product checkout and shared manual payment review workflows.

All monetary values are integer IRR. Course invoices are issued separately.
"""
from __future__ import annotations

from datetime import datetime, timezone
from secrets import token_hex

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AuditLog, Invoice, LearningProduct, OrderStatus, Payment, PaymentStatus,
    Enrollment, ProductOrder, ProductOrderItem, StudentProfile, User,
)
from app.services.notification_outbox import stage_notification


def _reference(prefix: str) -> str:
    return f"{prefix}-{datetime.now(timezone.utc):%Y%m%d}-{token_hex(4).upper()}"


async def create_product_order(
    session: AsyncSession, *, user_id: int, product_code: str, quantity: int = 1,
) -> tuple[ProductOrder, Invoice]:
    if quantity < 1 or quantity > 20:
        raise ValueError("تعداد باید بین ۱ تا ۲۰ باشد")
    user = await session.get(User, user_id)
    if user is None:
        raise LookupError("User not found")
    product = await session.scalar(select(LearningProduct).where(
        LearningProduct.code == product_code,
        LearningProduct.is_active.is_(True),
        LearningProduct.is_independent_sale.is_(True),
    ).with_for_update())
    if product is None:
        raise LookupError("Independent product not found or inactive")
    if product.default_price_irr is None or product.default_price_irr <= 0:
        raise ValueError("Product price is not configured")

    unit_price = int(product.default_price_irr)
    total = unit_price * quantity
    order = ProductOrder(
        order_number=_reference("CP"), user_id=user_id,
        status=OrderStatus.AWAITING_PAYMENT.value,
        subtotal_irr=total, discount_irr=0, total_irr=total,
    )
    order.items.append(ProductOrderItem(
        learning_product_id=product.id, quantity=quantity,
        unit_price_irr=unit_price, line_total_irr=total,
    ))
    session.add(order)
    await session.flush()
    invoice = Invoice(
        invoice_number=_reference("INV"), product_order_id=order.id,
        amount_irr=total,
    )
    session.add(invoice)
    session.add(AuditLog(
        actor_user_id=user_id, action="independent_product_order_created",
        entity_type="product_order", entity_id=str(order.id),
        details_json={"product_code": product.code, "quantity": quantity,
                      "total_irr": total, "invoice_number": invoice.invoice_number},
    ))
    await session.commit()
    await session.refresh(order)
    await session.refresh(invoice)
    return order, invoice


async def submit_manual_payment(
    session: AsyncSession, *, user_id: int, invoice_number: str,
    amount_irr: int, tracking_code: str | None = None,
    receipt_file_id: str | None = None, method: str = "manual_transfer",
) -> Payment:
    if amount_irr <= 0:
        raise ValueError("مبلغ پرداخت باید بیشتر از صفر باشد")
    if tracking_code is not None and len(tracking_code.strip()) > 100:
        raise ValueError("کد رهگیری نباید بیشتر از ۱۰۰ نویسه باشد")
    if receipt_file_id is not None and len(receipt_file_id) > 250:
        raise ValueError("شناسه رسید نامعتبر است")
    if len(method) > 40:
        raise ValueError("روش پرداخت نامعتبر است")
    invoice = await session.scalar(select(Invoice).where(
        Invoice.invoice_number == invoice_number,
    ).with_for_update())
    if invoice is None:
        raise LookupError("Invoice not found")
    order = await session.get(ProductOrder, invoice.product_order_id) if invoice.product_order_id else None
    if invoice.product_order_id is not None:
        if order is None or order.user_id != user_id:
            raise LookupError("Invoice not found for this user")
        if order.status in {OrderStatus.CANCELLED.value, OrderStatus.PAID.value,
                            OrderStatus.FULFILLED.value}:
            raise ValueError("این سفارش امکان ثبت پرداخت ندارد")
    elif invoice.enrollment_id is not None:
        enrollment_owner = await session.scalar(
            select(StudentProfile.user_id)
            .join(Enrollment, Enrollment.student_id == StudentProfile.id)
            .where(Enrollment.id == invoice.enrollment_id)
        )
        enrollment = await session.get(Enrollment, invoice.enrollment_id)
        if enrollment_owner != user_id or enrollment is None:
            raise LookupError("Invoice not found for this user")
        if enrollment.status not in {"confirmed", "completed"}:
            raise ValueError("برای این ثبت‌نام هنوز امکان پرداخت وجود ندارد")
    else:
        raise ValueError("Invoice source is not configured")
    paid_or_pending = await session.scalar(select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
        Payment.invoice_id == invoice.id,
        Payment.status.in_([PaymentStatus.PENDING.value, PaymentStatus.VERIFIED.value]),
    ))
    remaining = int(invoice.amount_irr) - int(paid_or_pending or 0)
    if amount_irr > remaining:
        raise ValueError("مبلغ از مانده قابل پرداخت بیشتر است")
    normalized_tracking = (tracking_code or "").strip() or None
    if normalized_tracking:
        duplicate_tracking = await session.scalar(select(Payment.id).where(
            Payment.invoice_id == invoice.id,
            Payment.tracking_code == normalized_tracking,
            Payment.status.in_([PaymentStatus.PENDING.value, PaymentStatus.VERIFIED.value]),
        ))
        if duplicate_tracking is not None:
            raise ValueError("این کد رهگیری قبلاً برای همین فاکتور ثبت شده است")
    payment = Payment(
        invoice_id=invoice.id, amount_irr=amount_irr,
        status=PaymentStatus.PENDING.value, method=method,
        tracking_code=normalized_tracking,
        receipt_file_id=receipt_file_id,
    )
    session.add(payment)
    await session.flush()
    session.add(AuditLog(
        actor_user_id=user_id, action="manual_payment_submitted",
        entity_type="payment", entity_id=str(payment.id),
        details_json={"invoice_number": invoice_number, "amount_irr": amount_irr},
    ))
    await session.commit()
    await session.refresh(payment)
    return payment


async def review_manual_payment(
    session: AsyncSession, *, payment_id: int, actor_user_id: int,
    decision: str, rejection_reason: str | None = None,
) -> tuple[Payment, int]:
    if decision not in {PaymentStatus.VERIFIED.value, PaymentStatus.REJECTED.value}:
        raise ValueError("Unsupported payment decision")
    actor = await session.get(User, actor_user_id)
    if actor is None or not actor.is_admin:
        raise PermissionError("بررسی پرداخت فقط برای مدیر مجاز است.")
    payment = await session.scalar(select(Payment).where(
        Payment.id == payment_id,
    ).with_for_update())
    if payment is None:
        raise LookupError("Payment not found")
    if payment.status != PaymentStatus.PENDING.value:
        raise ValueError("Payment is no longer pending review")
    invoice = await session.scalar(select(Invoice).where(
        Invoice.id == payment.invoice_id,
    ).with_for_update())
    if invoice is None or (invoice.product_order_id is None and invoice.enrollment_id is None):
        raise ValueError("Invoice source is not configured")
    order = None
    owner_user_id = None
    order = None
    if invoice.product_order_id is not None:
        order = await session.scalar(select(ProductOrder).where(
            ProductOrder.id == invoice.product_order_id,
        ).with_for_update())
        if order is None:
            raise LookupError("Order not found")
        owner_user_id = order.user_id
    elif invoice.enrollment_id is not None:
        owner_user_id = await session.scalar(
            select(StudentProfile.user_id)
            .join(Enrollment, Enrollment.student_id == StudentProfile.id)
            .where(Enrollment.id == invoice.enrollment_id)
        )
        if owner_user_id is None:
            raise LookupError("Enrollment owner not found")
    else:
        raise ValueError("Invoice source is not configured")
    old_status = payment.status
    payment.status = decision
    payment.verified_by_user_id = actor_user_id
    if decision == PaymentStatus.VERIFIED.value:
        payment.paid_at = datetime.now(timezone.utc)
        verified_total = await session.scalar(select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
            Payment.invoice_id == invoice.id,
            Payment.status == PaymentStatus.VERIFIED.value,
        ))
        if int(verified_total or 0) > int(invoice.amount_irr):
            raise ValueError("مجموع پرداخت‌های تأییدشده از مبلغ فاکتور بیشتر می‌شود")
        if int(verified_total or 0) == int(invoice.amount_irr) and order is not None:
            order.status = OrderStatus.PAID.value
    details = {"previous_status": old_status, "new_status": decision,
               "amount_irr": int(payment.amount_irr)}
    if rejection_reason:
        details["rejection_reason"] = rejection_reason[:500]
    session.add(AuditLog(
        actor_user_id=actor_user_id, action=f"manual_payment_{decision}",
        entity_type="payment", entity_id=str(payment.id), details_json=details,
    ))
    telegram_id = await session.scalar(select(User.telegram_id).where(User.id == owner_user_id))
    if telegram_id:
        status_fa = "تأیید شد" if payment.status == "verified" else "رد شد"
        notice = (
            f"وضعیت پرداخت شماره {payment.id}: {status_fa}.\n"
            + ("فاکتور پس از تکمیل مبلغ، تسویه‌شده محسوب می‌شود."
               if payment.status == "verified"
               else f"دلیل: {rejection_reason or 'برای پیگیری با پشتیبانی تماس بگیرید.'}")
        )
        stage_notification(
            session, dedupe_key=f"payment:{payment.id}:{payment.status}",
            recipient_telegram_id=int(telegram_id), message_text=notice,
        )
    await session.commit()
    return payment, int(telegram_id)


async def record_payment_refund(
    session: AsyncSession, *, payment_id: int, actor_user_id: int,
    reason: str | None = None,
) -> tuple[Payment, int]:
    """Record a completed full refund; this function never transfers money."""
    actor = await session.get(User, actor_user_id)
    if actor is None or not actor.is_admin:
        raise PermissionError("ثبت بازپرداخت فقط برای مدیر مجاز است.")
    payment = await session.scalar(
        select(Payment).where(Payment.id == payment_id).with_for_update()
    )
    if payment is None:
        raise LookupError("Payment not found")
    if payment.status != PaymentStatus.VERIFIED.value:
        raise ValueError("فقط پرداخت تأییدشده و بازپرداخت‌نشده قابل ثبت بازپرداخت است.")
    invoice = await session.scalar(
        select(Invoice).where(Invoice.id == payment.invoice_id).with_for_update()
    )
    if invoice is None:
        raise LookupError("Invoice not found")
    owner_user_id = None
    order = None
    if invoice.product_order_id is not None:
        order = await session.scalar(
            select(ProductOrder).where(ProductOrder.id == invoice.product_order_id).with_for_update()
        )
        if order is None:
            raise LookupError("Order not found")
        owner_user_id = order.user_id
    elif invoice.enrollment_id is not None:
        owner_user_id = await session.scalar(
            select(StudentProfile.user_id)
            .join(Enrollment, Enrollment.student_id == StudentProfile.id)
            .where(Enrollment.id == invoice.enrollment_id)
        )
    if owner_user_id is None:
        raise LookupError("Invoice owner not found")

    payment.status = PaymentStatus.REFUNDED.value
    # A refunded payment must not leave an unpaid product order marked as paid.
    # Preserve fulfilled orders: refunding money does not undo physical/digital fulfillment.
    if order is not None and order.status == OrderStatus.PAID.value:
        await session.flush()
        verified_total = await session.scalar(
            select(func.coalesce(func.sum(Payment.amount_irr), 0)).where(
                Payment.invoice_id == invoice.id,
                Payment.status == PaymentStatus.VERIFIED.value,
            )
        )
        if int(verified_total or 0) < int(invoice.amount_irr):
            order.status = OrderStatus.AWAITING_PAYMENT.value
    details = {"amount_irr": int(payment.amount_irr), "refund_scope": "full"}
    if reason:
        details["reason"] = reason.strip()[:500]
    session.add(AuditLog(
        actor_user_id=actor_user_id, action="manual_payment_refunded",
        entity_type="payment", entity_id=str(payment.id), details_json=details,
    ))
    telegram_id = await session.scalar(select(User.telegram_id).where(User.id == owner_user_id))
    if telegram_id:
        stage_notification(
            session, dedupe_key=f"payment:{payment.id}:refunded",
            recipient_telegram_id=int(telegram_id),
            message_text=(
                f"بازپرداخت کامل پرداخت شماره {payment.id} به مبلغ "
                f"{int(payment.amount_irr):,} ریال در سامانه ثبت شد. "
                "این پیام صرفاً ثبت سابقه را اعلام می‌کند؛ انتقال وجه خارج از بات انجام می‌شود."
            ),
        )
    await session.commit()
    return payment, int(telegram_id)


async def list_pending_payments(session: AsyncSession, limit: int = 30):
    """List pending payments for both course invoices and independent products."""
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    return (await session.execute(
        select(Payment, Invoice.invoice_number, ProductOrder.order_number,
               Enrollment.id, User.id, User.telegram_id)
        .join(Invoice, Payment.invoice_id == Invoice.id)
        .outerjoin(ProductOrder, Invoice.product_order_id == ProductOrder.id)
        .outerjoin(Enrollment, Invoice.enrollment_id == Enrollment.id)
        .outerjoin(StudentProfile, Enrollment.student_id == StudentProfile.id)
        .join(User, User.id == func.coalesce(ProductOrder.user_id, StudentProfile.user_id))
        .where(Payment.status == PaymentStatus.PENDING.value)
        .order_by(Payment.created_at.asc(), Payment.id.asc()).limit(limit)
    )).all()


async def list_pending_product_payments(session: AsyncSession, limit: int = 30):
    """Backward-compatible alias; includes every pending manual payment."""
    return await list_pending_payments(session, limit=limit)
