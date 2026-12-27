"""Add imported legacy student records without requiring Telegram accounts."""
from alembic import op
import sqlalchemy as sa

revision = "0002_imported_students"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "imported_students",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_file", sa.String(250), nullable=False),
        sa.Column("source_sheet", sa.String(100), nullable=False, server_default="Page1"),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(250)),
        sa.Column("first_name", sa.String(120)),
        sa.Column("last_name", sa.String(150)),
        sa.Column("father_name", sa.String(150)),
        sa.Column("national_code", sa.String(30)),
        sa.Column("alternate_code", sa.String(30)),
        sa.Column("student_mobile", sa.String(30)),
        sa.Column("father_mobile", sa.String(30)),
        sa.Column("landline_phone", sa.String(30)),
        sa.Column("gender", sa.String(20)),
        sa.Column("birth_date", sa.String(20)),
        sa.Column("join_date", sa.String(30)),
        sa.Column("last_login", sa.String(40)),
        sa.Column("language", sa.String(50)),
        sa.Column("address", sa.Text()),
        sa.Column("birth_place", sa.String(120)),
        sa.Column("city", sa.String(100)),
        sa.Column("province", sa.String(100)),
        sa.Column("education_level", sa.String(120)),
        sa.Column("field_of_study", sa.String(150)),
        sa.Column("occupation", sa.String(150)),
        sa.Column("registration_source", sa.String(100)),
        sa.Column("raw_data", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("imported_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("source_file", "source_sheet", "source_row_number", name="uq_imported_student_source_row"),
    )
    op.create_index("ix_imported_students_full_name", "imported_students", ["full_name"])
    op.create_index("ix_imported_students_national_code", "imported_students", ["national_code"])
    op.create_index("ix_imported_students_student_mobile", "imported_students", ["student_mobile"])


def downgrade():
    op.drop_index("ix_imported_students_student_mobile", table_name="imported_students")
    op.drop_index("ix_imported_students_national_code", table_name="imported_students")
    op.drop_index("ix_imported_students_full_name", table_name="imported_students")
    op.drop_table("imported_students")
