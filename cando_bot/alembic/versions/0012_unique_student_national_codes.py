"""Prevent concurrent duplicate student national-code links."""
from alembic import op
import sqlalchemy as sa


revision = "0012_unique_student_national_codes"
down_revision = "0011_imported_student_links"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    duplicates = bind.execute(sa.text(
        "SELECT COUNT(*) FROM ("
        "SELECT national_code FROM student_profiles "
        "WHERE national_code IS NOT NULL "
        "GROUP BY national_code HAVING COUNT(*) > 1"
        ") AS duplicate_codes"
    )).scalar_one()
    if duplicates:
        raise RuntimeError(
            "Cannot enforce unique student national codes: "
            f"{duplicates} duplicate value group(s) require manual review."
        )
    op.create_index(
        "uq_student_profiles_national_code_not_null",
        "student_profiles",
        ["national_code"],
        unique=True,
        postgresql_where=sa.text("national_code IS NOT NULL"),
        sqlite_where=sa.text("national_code IS NOT NULL"),
    )


def downgrade():
    op.drop_index(
        "uq_student_profiles_national_code_not_null",
        table_name="student_profiles",
    )
