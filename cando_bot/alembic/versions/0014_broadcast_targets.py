"""Create registered broadcast destinations."""
from alembic import op
import sqlalchemy as sa

revision = "0014_broadcast_targets"
down_revision = "0013_teacher_assignment_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "broadcast_targets",
        sa.Column("chat_id", sa.BigInteger(), primary_key=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("chat_type", sa.String(length=20), nullable=False),
        sa.Column("added_by_telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("chat_type IN ('channel', 'group')", name="ck_broadcast_target_type"),
    )
    op.create_index("ix_broadcast_targets_active_type", "broadcast_targets", ["is_active", "chat_type"])\n    op.execute("ALTER TABLE broadcast_targets ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("ix_broadcast_targets_active_type", table_name="broadcast_targets")
    op.drop_table("broadcast_targets")
