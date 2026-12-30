"""Add social-media staff capability and separated staff task streams."""
from alembic import op
import sqlalchemy as sa


revision = "0010_staff_task_streams"
down_revision = "0009_teacher_course_assignments"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column("is_social_media", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "staff_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("assigned_to_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completion_note", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("category IN ('support', 'social_media')", name="ck_staff_task_category"),
        sa.CheckConstraint("status IN ('open', 'in_progress', 'completed', 'cancelled')", name="ck_staff_task_status"),
    )
    op.create_index("ix_staff_tasks_category", "staff_tasks", ["category"])
    op.create_index("ix_staff_tasks_status", "staff_tasks", ["status"])
    op.create_index("ix_staff_tasks_assigned_to_user_id", "staff_tasks", ["assigned_to_user_id"])
    op.execute("ALTER TABLE staff_tasks ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_index("ix_staff_tasks_assigned_to_user_id", table_name="staff_tasks")
    op.drop_index("ix_staff_tasks_status", table_name="staff_tasks")
    op.drop_index("ix_staff_tasks_category", table_name="staff_tasks")
    op.drop_table("staff_tasks")
    op.drop_column("users", "is_social_media")
