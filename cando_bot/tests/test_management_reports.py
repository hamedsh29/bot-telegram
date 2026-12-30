import asyncio
from types import SimpleNamespace

from app.services.reports import get_management_summary


class FakeScalarSession:
    def __init__(self, values):
        self.values = iter(values)
        self.statements = []

    async def scalar(self, statement):
        self.statements.append(statement)
        return next(self.values)



def test_management_summary_counts_open_work_and_only_verified_money_as_paid():
    # Pending enrollments, open placements, unpaid invoice count, outstanding IRR,
    # pending payment count, pending payment amount IRR.
    session = FakeScalarSession([4, 2, 3, 5_500_000, 2, 1_250_000])
    result = asyncio.run(get_management_summary(session))
    assert result == {
        "pending_enrollments": 4,
        "open_placement_tests": 2,
        "unpaid_invoice_count": 3,
        "outstanding_irr": 5_500_000,
        "pending_payment_count": 2,
        "pending_payment_irr": 1_250_000,
    }


def test_unpaid_balance_query_deducts_only_verified_payments():
    session = FakeScalarSession([0, 0, 0, 0, 0, 0])
    asyncio.run(get_management_summary(session))
    unpaid_sql = str(session.statements[2].compile(compile_kwargs={"literal_binds": True}))
    assert "payments.status = 'verified'" in unpaid_sql
    pending_count_sql = str(session.statements[4].compile(compile_kwargs={"literal_binds": True}))
    assert "payments.status = 'pending'" in pending_count_sql


def test_finance_report_keeps_course_product_and_payment_totals_separate():
    from app.services.reports import get_finance_report

    session = FakeScalarSession([
        12, 90_000_000, 8, 55_000_000,
        4, 22_000_000, 2, 9_000_000,
        10, 64_000_000,
        8, 75_000_000, 3, 9_000_000, 1, 2, 2_000_000,
        4, 22_000_000,
    ])
    result = asyncio.run(get_finance_report(session))
    assert result == {
        "course_invoice_count": 12,
        "course_invoice_total_irr": 90_000_000,
        "course_unpaid_invoice_count": 8,
        "course_outstanding_irr": 55_000_000,
        "product_invoice_count": 4,
        "product_invoice_total_irr": 22_000_000,
        "product_unpaid_invoice_count": 2,
        "product_outstanding_irr": 9_000_000,
        "unpaid_invoice_count": 10,
        "outstanding_irr": 64_000_000,
        "verified_payment_count": 8,
        "verified_payment_irr": 75_000_000,
        "pending_payment_count": 3,
        "pending_payment_irr": 9_000_000,
        "rejected_payment_count": 1,
        "refunded_payment_count": 2,
        "refunded_payment_irr": 2_000_000,
        "product_order_count": 4,
        "product_order_total_irr": 22_000_000,
    }
    course_sql = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
    product_sql = str(session.statements[4].compile(compile_kwargs={"literal_binds": True}))
    assert "invoices.enrollment_id IS NOT NULL" in course_sql
    assert "invoices.product_order_id IS NOT NULL" in product_sql
    assert "payments.status = 'verified'" in str(session.statements[2].compile(compile_kwargs={"literal_binds": True}))


def test_debtors_report_exposes_verified_and_pending_amounts_separately():
    from types import SimpleNamespace
    from app.services.reports import get_debtors_report

    invoice = SimpleNamespace(
        id=9, invoice_number="INV-9", enrollment_id=3, product_order_id=None,
        amount_irr=2_000_000, due_at=None, issued_at=None,
    )

    class DebtorSession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            return SimpleNamespace(all=lambda: [(invoice, "آزاده رضایی", "09120000000", 500_000, 300_000, 1_500_000)])

        async def scalar(self, statement):
            self.statements.append(statement)
            return 1 if len(self.statements) == 2 else 1_500_000

    session = DebtorSession()
    result = asyncio.run(get_debtors_report(session, limit=30))
    assert result["invoice_count"] == 1
    assert result["outstanding_irr"] == 1_500_000
    assert result["rows"][0]["verified_irr"] == 500_000
    assert result["rows"][0]["pending_irr"] == 300_000
    assert result["rows"][0]["balance_irr"] == 1_500_000
    sql = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
    assert "payments.status = 'verified'" in sql
    assert "payments.status = 'pending'" in sql
    assert "invoices.enrollment_id" in sql and "invoices.product_order_id" in sql
    from sqlalchemy.dialects import postgresql
    postgres_sql = session.statements[0].compile(dialect=postgresql.dialect())
    assert "NULLS LAST" in str(postgres_sql)


def test_debtors_limit_is_bounded():
    from app.services.reports import get_debtors_report

    class DebtorSession:
        def __init__(self):
            self.statement = None

        async def execute(self, statement):
            self.statement = statement
            return SimpleNamespace(all=lambda: [])

        async def scalar(self, statement):
            return 0

    from types import SimpleNamespace
    session = DebtorSession()
    asyncio.run(get_debtors_report(session, limit=10000))
    assert "LIMIT 100" in str(session.statement.compile(compile_kwargs={"literal_binds": True}))


def test_debtors_report_supports_bounded_offset_pagination():
    from app.services.reports import get_debtors_report

    class DebtorSession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            return SimpleNamespace(all=lambda: [])

        async def scalar(self, statement):
            self.statements.append(statement)
            return 25 if len(self.statements) == 2 else 50_000

    session = DebtorSession()
    result = asyncio.run(get_debtors_report(session, limit=10, offset=10))
    sql = str(session.statements[0].compile(compile_kwargs={"literal_binds": True}))
    assert "LIMIT 10 OFFSET 10" in sql
    assert result["invoice_count"] == 25
    assert result["total_pages"] == 3
    assert result["offset"] == 10
    assert result["limit"] == 10


def test_debtors_offset_never_negative_and_limit_never_exceeds_100():
    from app.services.reports import get_debtors_report

    class DebtorSession:
        def __init__(self):
            self.statement = None
        async def execute(self, statement):
            self.statement = statement
            return SimpleNamespace(all=lambda: [])
        async def scalar(self, statement):
            return 0

    session = DebtorSession()
    result = asyncio.run(get_debtors_report(session, limit=500, offset=-20))
    sql = str(session.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "LIMIT 100 OFFSET 0" in sql
    assert result["limit"] == 100
    assert result["offset"] == 0
