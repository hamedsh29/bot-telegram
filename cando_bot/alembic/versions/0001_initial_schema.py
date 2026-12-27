"""Initial CANDO schema."""
from alembic import op
from app.db.base import Base
from app.db import models  # noqa: F401

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=[t for t in Base.metadata.sorted_tables if t.name != "imported_students"])


def downgrade():
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=[t for t in reversed(Base.metadata.sorted_tables) if t.name != "imported_students"])
