from app.services.student_records import update_student_profile
from app.services.placement import decide_placement_test
from app.services.finance import get_student_financial_summary, get_user_financial_summary


def test_student_record_services_are_async_and_exposed():
    import inspect
    assert inspect.iscoroutinefunction(update_student_profile)
    assert inspect.iscoroutinefunction(get_student_financial_summary)
    assert inspect.iscoroutinefunction(get_user_financial_summary)
    assert inspect.iscoroutinefunction(decide_placement_test)


def test_placement_decision_validates_supported_status_and_score():
    import inspect
    source = inspect.getsource(decide_placement_test)
    assert '"completed"' in source
    assert "0 <= float(score) <= 100" in source
    assert "recommended_level" in source


def test_finance_summary_is_irr_and_includes_pending_payments():
    import inspect
    source = inspect.getsource(get_user_financial_summary)
    assert '"currency": "IRR"' in source
    assert 'Payment.status == "pending"' in source
    assert '"outstanding_irr"' in source


def test_student_profile_update_writes_audit_log_in_same_transaction():
    import inspect
    source = inspect.getsource(update_student_profile)
    assert 'AuditLog(' in source
    assert 'actor_user_id=actor_user_id' in source
    assert '"changed_fields": changes' in source
    assert '"before": before[field]' not in source
    assert '"after": after[field]' not in source
    assert source.index('session.add(AuditLog(') < source.index('await session.commit()')


def test_student_record_includes_independent_product_orders_and_their_invoices():
    import inspect
    from app.services.student_records import get_student_record
    source = inspect.getsource(get_student_record)
    assert 'ProductOrder.user_id == profile.user_id' in source
    assert 'Invoice.product_order_id.in_(order_ids)' in source
    assert '"product_orders": list(product_orders)' in source


def test_user_financial_summary_includes_pack_buyers_without_student_profile():
    import asyncio
    from app.services.finance import get_user_financial_summary

    class FakeSession:
        def __init__(self):
            self.values = iter([11_000_000, 2_000_000, 1_000_000, 500_000, 250_000])
            self.statements = []

        async def scalar(self, statement):
            self.statements.append(statement)
            return next(self.values)

    session = FakeSession()
    result = asyncio.run(get_user_financial_summary(session, user_id=42))
    assert result == {
        "currency": "IRR",
        "invoice_total_irr": 11_000_000,
        "verified_payments_irr": 2_000_000,
        "pending_payments_irr": 1_000_000,
        "refunded_payments_irr": 500_000,
        "rejected_payments_irr": 250_000,
        "outstanding_irr": 9_000_000,
    }
    invoice_sql = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
    assert "product_orders.user_id = 42" in invoice_sql
    assert "student_profiles.user_id = 42" in invoice_sql
    verified_sql = str(session.statements[1].compile(compile_kwargs={"literal_binds": True}))
    assert "payments.status = 'verified'" in verified_sql
    pending_sql = str(session.statements[2].compile(compile_kwargs={"literal_binds": True}))
    assert "payments.status = 'pending'" in pending_sql
    refunded_sql = str(session.statements[3].compile(compile_kwargs={"literal_binds": True}))
    assert "payments.status = 'refunded'" in refunded_sql
    rejected_sql = str(session.statements[4].compile(compile_kwargs={"literal_binds": True}))
    assert "payments.status = 'rejected'" in rejected_sql


def test_student_financial_status_does_not_require_a_student_profile():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index("async def student_financial_status")
    end = source.index("@router.message(Command(\"placement_decide\"))", start)
    handler = source[start:end]
    assert "get_user_financial_summary(session, user.id)" in handler
    assert "profile is None" not in handler


def test_placement_decision_rejects_non_admin_actor():
    import asyncio
    import pytest
    from types import SimpleNamespace
    from app.services.placement import decide_placement_test

    class FakeSession:
        async def get(self, model, key):
            return SimpleNamespace(id=key, is_admin=False)
        async def scalar(self, statement):
            raise AssertionError("Placement request must not be queried for unauthorized actor")

    with pytest.raises(PermissionError, match="فقط برای مدیر"):
        asyncio.run(decide_placement_test(
            FakeSession(), 5, status="completed", actor_user_id=22,
            score=80, recommended_level="B1",
        ))


def test_student_profile_update_rejects_non_admin_actor_before_reading_profile():
    import asyncio
    import pytest
    from types import SimpleNamespace

    class FakeSession:
        async def get(self, model, key):
            return SimpleNamespace(id=key, is_admin=False)
        async def scalar(self, statement):
            raise AssertionError("Profile must not be queried for unauthorized actor")

    with pytest.raises(PermissionError, match="فقط برای مدیر"):
        asyncio.run(update_student_profile(
            FakeSession(), 3, full_name="Test Student", mobile="09123456789",
            actor_user_id=22,
        ))
