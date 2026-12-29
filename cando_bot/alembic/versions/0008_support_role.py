"""Add a dedicated support-team permission to users."""
from alembic import op
import sqlalchemy as sa

revision = "0008_support_role"
down_revision = "0007_payment_integrity"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("is_support", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("users", "is_support", server_default=None)


def downgrade():
    op.drop_column("users", "is_support")
