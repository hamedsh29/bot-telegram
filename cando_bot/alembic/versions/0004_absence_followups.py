"""Track support follow-up after learner absences."""
from alembic import op
import sqlalchemy as sa

revision = "0004_absence_followups"
down_revision = "0003_teacher_reports"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "absence_followups" not in inspector.get_table_names():
        op.create_table(
            "absence_followups",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("attendance_id", sa.Integer(), sa.ForeignKey("attendance.id", ondelete="CASCADE"), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("contact_note", sa.Text()),
            sa.Column("contacted_by_user_id", sa.Integer(), sa.ForeignKey("users.id")),
            sa.Column("contacted_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.UniqueConstraint("attendance_id", name="uq_absence_followup_attendance"),
        )
    inspector = sa.inspect(bind)
    if "ix_absence_followups_status" not in {i["name"] for i in inspector.get_indexes("absence_followups")}:
        op.create_index("ix_absence_followups_status", "absence_followups", ["status"])


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "absence_followups" in inspector.get_table_names():
        indexes = {i["name"] for i in inspector.get_indexes("absence_followups")}
        if "ix_absence_followups_status" in indexes:
            op.drop_index("ix_absence_followups_status", table_name="absence_followups")
        op.drop_table("absence_followups")
