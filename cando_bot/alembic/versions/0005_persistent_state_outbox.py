"""Add persistent conversation snapshots and notification outbox.

The initial revision builds tables from the live SQLAlchemy metadata.  On a fresh
install these tables may already exist; on older installations this revision
creates them.  The guards keep both upgrade paths safe.
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_state_outbox"
down_revision = "0004_absence_followups"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "conversation_states" not in tables:
        op.create_table(
            "conversation_states",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("chat_id", sa.BigInteger(), nullable=False),
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("state", sa.String(200)),
            sa.Column("data_json", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("chat_id", "user_id", name="uq_conversation_chat_user"),
        )
        op.create_index("ix_conversation_states_chat_id", "conversation_states", ["chat_id"])
        op.create_index("ix_conversation_states_user_id", "conversation_states", ["user_id"])

    if "notification_outbox" not in tables:
        op.create_table(
            "notification_outbox",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("dedupe_key", sa.String(180), nullable=False),
            sa.Column("recipient_telegram_id", sa.BigInteger(), nullable=False),
            sa.Column("message_text", sa.Text(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="5"),
            sa.Column("due_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("lease_until", sa.DateTime(timezone=True)),
            sa.Column("last_error", sa.Text()),
            sa.Column("sent_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("dedupe_key", name="uq_notification_dedupe_key"),
            sa.CheckConstraint("attempts >= 0", name="ck_notification_attempts_nonnegative"),
        )
        op.create_index("ix_notification_outbox_recipient_telegram_id", "notification_outbox", ["recipient_telegram_id"])
        op.create_index("ix_notification_outbox_status", "notification_outbox", ["status"])
        op.create_index("ix_notification_outbox_due_at", "notification_outbox", ["due_at"])


def downgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "notification_outbox" in tables:
        op.drop_table("notification_outbox")
    if "conversation_states" in tables:
        op.drop_table("conversation_states")
