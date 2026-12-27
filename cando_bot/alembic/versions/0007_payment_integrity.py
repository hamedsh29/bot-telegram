"""Enforce positive payment amounts and supported payment states."""
from alembic import op
import sqlalchemy as sa

revision = "0007_payment_integrity"
down_revision = "0006_fsm_scope"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    constraints = {item["name"] for item in inspector.get_check_constraints("payments")}
    if "ck_payment_amount_positive" not in constraints:
        op.create_check_constraint(
            "ck_payment_amount_positive", "payments", "amount_irr > 0"
        )
    if "ck_payment_status_valid" not in constraints:
        op.create_check_constraint(
            "ck_payment_status_valid",
            "payments",
            "status IN ('pending', 'verified', 'rejected', 'refunded')",
        )


def downgrade():
    bind = op.get_bind()
    constraints = {item["name"] for item in sa.inspect(bind).get_check_constraints("payments")}
    if "ck_payment_status_valid" in constraints:
        op.drop_constraint("ck_payment_status_valid", "payments", type_="check")
    if "ck_payment_amount_positive" in constraints:
        op.drop_constraint("ck_payment_amount_positive", "payments", type_="check")
