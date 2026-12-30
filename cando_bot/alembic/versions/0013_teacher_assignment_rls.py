"""Enable row-level security on teacher course assignments."""

from alembic import op


revision = "0013_teacher_assignment_rls"
down_revision = "0012_student_national_code"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE teacher_course_assignments ENABLE ROW LEVEL SECURITY"
    )


def downgrade():
    op.execute(
        "ALTER TABLE teacher_course_assignments DISABLE ROW LEVEL SECURITY"
    )
