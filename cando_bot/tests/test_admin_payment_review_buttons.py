from pathlib import Path


def test_admin_pending_payments_use_inline_review_buttons():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    keyboard = source[source.index("def _pending_payments_keyboard"):source.index("async def _send_pending_enrollments")]
    dashboard = source[source.index('elif action == "product_payments":'):source.index('elif action == "attendance":')]

    assert 'admin_payment_review:{payment.id}:verified' in keyboard
    assert 'admin_payment_review:{payment.id}:rejected' in keyboard
    assert "_pending_payments_keyboard(rows)" in dashboard
    assert "/payment_decide" not in dashboard


def test_payment_review_callbacks_enforce_admin_and_rejection_reason():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index('@router.callback_query(F.data.startswith("admin_payment_review:"))')
    end = source.index('@router.message(Command("payment_refund"))', start)
    routes = source[start:end]

    assert "await _admin_user(callback.from_user.id)" in routes
    assert "PaymentReviewStates.rejection_reason" in routes
    assert 'decision="verified"' in routes
    assert 'decision="rejected"' in routes
    assert "rejection_reason=reason" in routes
    assert "await state.clear()" in routes
