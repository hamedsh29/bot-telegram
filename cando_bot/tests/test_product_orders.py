import inspect

from app.services import product_orders


def test_product_checkout_is_separate_from_course_enrollment():
    source = inspect.getsource(product_orders.create_product_order)
    assert 'LearningProduct.is_independent_sale.is_(True)' in source
    assert 'ProductOrderItem' in source
    assert 'Invoice(' in source
    assert 'Enrollment(' not in source


def test_manual_payment_requires_owner_and_caps_amount_to_remaining():
    source = inspect.getsource(product_orders.submit_manual_payment)
    assert 'order.user_id != user_id' in source
    assert 'amount_irr > remaining' in source
    assert 'PaymentStatus.PENDING.value' in source


def test_payment_review_is_admin_audited_and_notifies_order_owner():
    source = inspect.getsource(product_orders.review_manual_payment)
    assert "actor = await session.get(User, actor_user_id)" in source
    assert "actor is None or not actor.is_admin" in source
    assert 'PaymentStatus.VERIFIED.value' in source
    assert 'PaymentStatus.REJECTED.value' in source
    assert 'AuditLog(' in source
    assert 'OrderStatus.PAID.value' in source
    assert 'telegram_id' in source


def test_product_order_service_functions_are_async():
    for function in (
        product_orders.create_product_order,
        product_orders.submit_manual_payment,
        product_orders.review_manual_payment,
        product_orders.list_pending_product_payments,
        product_orders.list_pending_payments,
    ):
        assert inspect.iscoroutinefunction(function)


def test_telegram_handlers_expose_pack_checkout_and_admin_review():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    for command in ("buy_pack", "pay_invoice", "pack_payments", "pack_payment_decide"):
        assert f'Command("{command}")' in source
    assert "submit_manual_payment(" in source
    assert "review_manual_payment(" in source
    assert 'split(maxsplit=3)' in source


def test_attendance_and_management_report_commands_are_admin_scoped():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    for command in ("attendance", "attendance_report", "reports"):
        assert f'Command("{command}")' in source
    assert source.count('if await _admin_user(message.from_user.id) is None:') >= 2
    assert "mark_attendance(" in source
    assert "get_course_attendance_report(" in source
    assert "get_management_summary(" in source


def test_payment_schema_rejects_nonpositive_amounts_and_unknown_statuses():
    from app.db.models import Payment

    checks = {item.name: str(item.sqltext) for item in Payment.__table__.constraints
              if getattr(item, "sqltext", None) is not None}
    assert "amount_irr > 0" in checks["ck_payment_amount_positive"]
    assert "pending" in checks["ck_payment_status_valid"]
    assert "verified" in checks["ck_payment_status_valid"]
    assert "rejected" in checks["ck_payment_status_valid"]
    assert "refunded" in checks["ck_payment_status_valid"]


def test_manual_payment_rejects_oversized_metadata_before_database_access():
    import asyncio
    import pytest

    class UnusedSession:
        async def scalar(self, statement):
            raise AssertionError("Database must not be queried for invalid input")

    async def run_checks():
        with pytest.raises(ValueError, match="۱۰۰ نویسه"):
            await product_orders.submit_manual_payment(
                UnusedSession(), user_id=1, invoice_number="INV-1", amount_irr=100,
                tracking_code="x" * 101,
            )
        with pytest.raises(ValueError, match="شناسه رسید"):
            await product_orders.submit_manual_payment(
                UnusedSession(), user_id=1, invoice_number="INV-1", amount_irr=100,
                receipt_file_id="x" * 251,
            )
        with pytest.raises(ValueError, match="روش پرداخت"):
            await product_orders.submit_manual_payment(
                UnusedSession(), user_id=1, invoice_number="INV-1", amount_irr=100,
                method="x" * 41,
            )

    asyncio.run(run_checks())


def test_payment_integrity_migration_follows_fsm_scope():
    from pathlib import Path
    migration = Path("alembic/versions/0007_payment_integrity.py").read_text(encoding="utf-8")
    assert 'revision = "0007_payment_integrity"' in migration
    assert 'down_revision = "0006_fsm_scope"' in migration
    assert "ck_payment_amount_positive" in migration
    assert "ck_payment_status_valid" in migration


def test_absence_followup_service_checks_admin_or_support_role():
    from pathlib import Path
    source = Path("app/services/attendance.py").read_text(encoding="utf-8")
    assert "actor = await session.get(User, actor_user_id)" in source
    assert "actor.is_admin or actor.is_support" in source


def test_payment_review_locks_invoice_and_prevents_verified_overpayment():
    source = inspect.getsource(product_orders.review_manual_payment)
    assert 'select(Invoice).where(' in source
    assert '.with_for_update()' in source
    assert 'verified_total' in source
    assert 'int(verified_total or 0) > int(invoice.amount_irr)' in source
    assert 'مجموع پرداخت‌های تأییدشده از مبلغ فاکتور بیشتر می‌شود' in source


def test_payment_audit_does_not_store_tracking_code():
    source = inspect.getsource(product_orders.submit_manual_payment)
    assert '"tracking_code": payment.tracking_code' not in source
    assert '"invoice_number": invoice_number' in source


def test_course_invoice_payment_is_supported_and_separate_from_pack_checkout():
    source = inspect.getsource(product_orders.submit_manual_payment)
    assert 'invoice.enrollment_id is not None' in source
    assert 'enrollment.status not in {"confirmed", "completed"}' in source
    review = inspect.getsource(product_orders.review_manual_payment)
    assert 'elif invoice.enrollment_id is not None' in review
    assert 'This workflow only reviews independent product orders' not in review


def test_pending_payment_queue_includes_course_and_product_invoices():
    source = inspect.getsource(product_orders.list_pending_payments)
    assert 'outerjoin(Enrollment' in source
    assert 'outerjoin(ProductOrder' in source
    assert 'StudentProfile.user_id' in source


def test_course_invoice_issuance_is_admin_only_and_idempotent():
    from app.services import course_invoices
    source = inspect.getsource(course_invoices.issue_course_invoice)
    assert 'actor is None or not actor.is_admin' in source
    assert 'enrollment.status not in {"confirmed", "completed"}' in source
    assert 'Invoice.enrollment_id == enrollment.id' in source
    assert 'course.price_irr' in source
    assert 'stage_notification(' in source


def test_telegram_admin_has_course_invoice_command_and_unified_payment_queue():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    assert 'Command("course_invoice")' in source
    assert 'issue_course_invoice(' in source
    assert 'list_pending_payments(session, limit=30)' in source
    assert 'تمام پرداخت‌های در انتظار بررسی' in source


def test_admin_payment_commands_keep_legacy_aliases_and_add_generic_names():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    assert 'Command("payments")' in source
    assert 'Command("pack_payments")' in source
    assert 'Command("payment_decide")' in source
    assert 'Command("pack_payment_decide")' in source


def test_free_course_invoice_does_not_offer_payment_command():
    from app.services import course_invoices
    service = inspect.getsource(course_invoices.issue_course_invoice)
    assert 'course.price_irr' in service
    assert 'amount_irr > 0' in service
    assert 'این دوره رایگان است و نیازی به پرداخت ندارد.' in service
    from pathlib import Path
    handler = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    assert 'if invoice.amount_irr > 0 else "این دوره رایگان است و نیازی به پرداخت ندارد."' in handler


def test_payment_submission_audits_real_payment_id_and_blocks_duplicate_tracking():
    source = inspect.getsource(product_orders.submit_manual_payment)
    assert 'await session.flush()' in source
    assert 'entity_id=str(payment.id)' in source
    assert 'duplicate_tracking' in source
    assert 'این کد رهگیری قبلاً برای همین فاکتور ثبت شده است' in source


def test_refund_service_is_admin_only_full_refund_and_audited():
    source = inspect.getsource(product_orders.record_payment_refund)
    assert "actor is None or not actor.is_admin" in source
    assert "PaymentStatus.VERIFIED.value" in source
    assert "PaymentStatus.REFUNDED.value" in source
    assert "payment.verified_by_user_id = actor_user_id" not in source
    assert 'action="manual_payment_refunded"' in source
    assert 'entity_id=str(payment.id)' in source
    assert 'refund_scope' in source
    assert "انتقال وجه خارج از بات انجام می‌شود" in source
    assert "order.status == OrderStatus.PAID.value" in source
    assert "order.status = OrderStatus.AWAITING_PAYMENT.value" in source
    assert "Payment.status == PaymentStatus.VERIFIED.value" in source


def test_refund_command_is_admin_scoped_and_explicit_about_external_transfer():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    assert 'Command("payment_refund")' in source
    assert "record_payment_refund(" in source
    assert "انتقال وجه توسط بات انجام نشده است" in source

def test_course_refund_initializes_product_order_as_none():
    source = inspect.getsource(product_orders.record_payment_refund)
    assert 'owner_user_id = None' in source
    assert 'order = None' in source
    assert 'if invoice.product_order_id is not None:' in source
    assert 'elif invoice.enrollment_id is not None:' in source
    assert 'if order is not None and order.status == OrderStatus.PAID.value:' in source
