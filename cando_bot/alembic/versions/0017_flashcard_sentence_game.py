"""Add sentence quiz and learner flashcard progress."""
from alembic import op
import sqlalchemy as sa

revision = "0017_flashcard_sentence_game"
down_revision = "0016_language_game_attempts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_language_game_code", "language_game_attempts", type_="check")
    op.create_check_constraint(
        "ck_language_game_code",
        "language_game_attempts",
        "game_code IN ('vocabulary','grammar','sentence')",
    )
    op.create_table(
        "language_flashcard_progress",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        sa.Column("word", sa.String(120), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="known"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("telegram_id", "word", name="uq_flashcard_progress_user_word"),
        sa.CheckConstraint("status IN ('known')", name="ck_flashcard_progress_status"),
    )
    op.create_index(
        "ix_flashcard_progress_user_reviewed",
        "language_flashcard_progress",
        ["telegram_id", "reviewed_at"],
    )
    op.execute('ALTER TABLE "language_flashcard_progress" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.drop_index("ix_flashcard_progress_user_reviewed", table_name="language_flashcard_progress")
    op.drop_table("language_flashcard_progress")
    op.drop_constraint("ck_language_game_code", "language_game_attempts", type_="check")
    op.create_check_constraint(
        "ck_language_game_code",
        "language_game_attempts",
        "game_code IN ('vocabulary','grammar')",
    )
