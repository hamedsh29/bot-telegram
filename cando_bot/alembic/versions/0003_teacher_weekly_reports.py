"""Add teacher access and weekly teaching reports.

The initial schema migration currently derives tables from model metadata, so
this migration guards against objects already created by a fresh install.
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_teacher_reports"
down_revision = "0002_imported_students"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "is_teacher" not in {c["name"] for c in inspector.get_columns("users")}:
        op.add_column("users", sa.Column("is_teacher", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "teacher_weekly_reports" not in inspector.get_table_names():
        op.create_table(
            "teacher_weekly_reports",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("teacher_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("course_offering_id", sa.Integer(), sa.ForeignKey("course_offerings.id"), nullable=False),
            sa.Column("week_start", sa.Date(), nullable=False),
            sa.Column("sessions_held", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("present_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("absent_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("topics", sa.Text(), nullable=False),
            sa.Column("issues", sa.Text()),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("teacher_user_id", "course_offering_id", "week_start", name="uq_teacher_course_week_report"),
            sa.CheckConstraint("sessions_held >= 0 AND present_count >= 0 AND absent_count >= 0", name="ck_teacher_report_counts_nonnegative"),
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "teacher_weekly_reports" in inspector.get_table_names():
        op.drop_table("teacher_weekly_reports")
    if "is_teacher" in {c["name"] for c in inspector.get_columns("users")}:
        op.drop_column("users", "is_teacher")
