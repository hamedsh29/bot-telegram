"""Track manual links from imported legacy students to Telegram profiles."""
from alembic import op
import sqlalchemy as sa


revision = "0011_imported_student_links"
down_revision = "0010_staff_task_streams"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "imported_students",
        sa.Column("linked_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column(
        "imported_students",
        sa.Column("linked_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.add_column(
        "imported_students",
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_imported_students_linked_user_id",
        "imported_students",
        ["linked_user_id"],
        unique=True,
    )


def downgrade():
    op.drop_index("ix_imported_students_linked_user_id", table_name="imported_students")
    op.drop_column("imported_students", "linked_at")
    op.drop_column("imported_students", "linked_by_user_id")
    op.drop_column("imported_students", "linked_user_id")
