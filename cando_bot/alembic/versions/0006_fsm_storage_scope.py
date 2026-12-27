"""Scope persistent FSM records by the complete aiogram StorageKey."""
from alembic import op
import sqlalchemy as sa

revision = "0006_fsm_scope"
down_revision = "0005_state_outbox"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("conversation_states")}
    unique_constraints = {item["name"] for item in inspector.get_unique_constraints("conversation_states")}

    if "bot_id" not in columns:
        op.add_column("conversation_states", sa.Column("bot_id", sa.BigInteger(), nullable=False, server_default="0"))
    if "thread_id" not in columns:
        op.add_column("conversation_states", sa.Column("thread_id", sa.BigInteger(), nullable=False, server_default="0"))
    if "business_connection_id" not in columns:
        op.add_column("conversation_states", sa.Column("business_connection_id", sa.String(length=128), nullable=False, server_default=""))
    if "destiny" not in columns:
        op.add_column("conversation_states", sa.Column("destiny", sa.String(length=64), nullable=False, server_default="default"))

    if "uq_conversation_chat_user" in unique_constraints:
        op.drop_constraint("uq_conversation_chat_user", "conversation_states", type_="unique")
    if "uq_conversation_scope" not in unique_constraints:
        op.create_unique_constraint(
            "uq_conversation_scope",
            "conversation_states",
            ["bot_id", "chat_id", "thread_id", "business_connection_id", "user_id", "destiny"],
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("conversation_states")}
    unique_constraints = {item["name"] for item in inspector.get_unique_constraints("conversation_states")}
    if "uq_conversation_scope" in unique_constraints:
        op.drop_constraint("uq_conversation_scope", "conversation_states", type_="unique")
    if "uq_conversation_chat_user" not in unique_constraints:
        op.create_unique_constraint("uq_conversation_chat_user", "conversation_states", ["chat_id", "user_id"])
    for column in ("destiny", "business_connection_id", "thread_id", "bot_id"):
        if column in columns:
            op.drop_column("conversation_states", column)
