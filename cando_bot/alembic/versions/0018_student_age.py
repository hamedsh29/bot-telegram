"""Add learner age to student profiles.

Revision ID: 0018_student_age
Revises: 0017_flashcard_sentence_game
"""
from alembic import op
import sqlalchemy as sa

revision = "0018_student_age"
down_revision = "0017_flashcard_sentence_game"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("student_profiles", sa.Column("age", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("student_profiles", "age")
