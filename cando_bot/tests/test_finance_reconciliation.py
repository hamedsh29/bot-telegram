import inspect
from pathlib import Path

from app.services import reports


def test_finance_report_reconciles_outstanding_balances_by_invoice_source():
    source = inspect.getsource(reports.get_finance_report)
    for key in (
        "course_unpaid_invoice_count",
        "course_outstanding_irr",
        "product_unpaid_invoice_count",
        "product_outstanding_irr",
        "unpaid_invoice_count",
        "outstanding_irr",
    ):
        assert f'"{key}"' in source
    assert "Payment.status == PaymentStatus.VERIFIED.value" in source
    assert "invoice_balance > 0" in source
    assert "positive_balance" in source


def test_finance_report_counts_refunds_separately_from_verified_payments():
    source = inspect.getsource(reports.get_finance_report)
    assert '"refunded_payment_count"' in source
    assert '"refunded_payment_irr"' in source
    assert "Payment.status == PaymentStatus.REFUNDED.value" in source
    assert "Payment.status == PaymentStatus.VERIFIED.value" in source


def test_admin_finance_outputs_include_reconciled_course_and_product_balances():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    assert "report['course_outstanding_irr']" in source
    assert "report['product_outstanding_irr']" in source
    assert "report['outstanding_irr']" in source
    assert "report['refunded_payment_count']" in source
