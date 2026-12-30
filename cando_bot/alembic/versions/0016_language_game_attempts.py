"""Persist learner language-game results."""
from alembic import op
import sqlalchemy as sa

revision = "0016_language_game_attempts"
down_revision = "0015_media_learning"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "language_game_attempts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False, index=True),
        sa.Column("game_code", sa.String(40), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("score >= 0 AND total > 0 AND score <= total", name="ck_language_game_score"),
        sa.CheckConstraint("game_code IN ('vocabulary','grammar')", name="ck_language_game_code"),
    )
    op.create_index(
        "ix_language_game_attempts_user_completed",
        "language_game_attempts",
        ["telegram_id", "completed_at"],
    )
    op.execute('ALTER TABLE "language_game_attempts" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.drop_index("ix_language_game_attempts_user_completed", table_name="language_game_attempts")
    op.drop_table("language_game_attempts")
