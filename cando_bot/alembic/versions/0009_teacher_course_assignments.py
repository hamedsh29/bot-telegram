"""Add explicit teacher-to-course assignments."""
from alembic import op
import sqlalchemy as sa


revision = "0009_teacher_course_assignments"
down_revision = "0008_support_role"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "teacher_course_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("teacher_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("course_offering_id", sa.Integer(), sa.ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("teacher_user_id", "course_offering_id", name="uq_teacher_course_assignment"),
    )
    op.create_index("ix_teacher_course_assignments_teacher_user_id", "teacher_course_assignments", ["teacher_user_id"])
    op.create_index("ix_teacher_course_assignments_course_offering_id", "teacher_course_assignments", ["course_offering_id"])


def downgrade():
    op.drop_index("ix_teacher_course_assignments_course_offering_id", table_name="teacher_course_assignments")
    op.drop_index("ix_teacher_course_assignments_teacher_user_id", table_name="teacher_course_assignments")
    op.drop_table("teacher_course_assignments")
