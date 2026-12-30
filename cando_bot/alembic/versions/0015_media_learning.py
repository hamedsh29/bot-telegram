"""Add reusable Telegram media assets and course/product media mappings."""
from alembic import op
import sqlalchemy as sa

revision = "0015_media_learning"
down_revision = "0014_broadcast_targets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "media_assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("telegram_file_id", sa.String(512), nullable=False),
        sa.Column("telegram_file_unique_id", sa.String(256), nullable=True),
        sa.Column("media_type", sa.String(20), nullable=False),
        sa.Column("title", sa.String(250), nullable=True),
        sa.Column("caption", sa.Text(), nullable=True),
        sa.Column("mime_type", sa.String(150), nullable=True),
        sa.Column("file_size", sa.BigInteger(), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by_telegram_id", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "media_type IN ('photo','video','audio','document','voice','video_note')",
            name="ck_media_assets_type",
        ),
    )
    op.create_index("ix_media_assets_active_type", "media_assets", ["is_active", "media_type"])
    op.create_index("ix_media_assets_file_unique", "media_assets", ["telegram_file_unique_id"])

    op.create_table(
        "course_media_assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("course_offering_id", sa.Integer(), sa.ForeignKey("course_offerings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("media_asset_id", sa.Integer(), sa.ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False, server_default="sample"),
        sa.Column("access_level", sa.String(20), nullable=False, server_default="public"),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lesson_title", sa.String(250), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("purpose IN ('cover','gallery','promo','sample','lesson')", name="ck_course_media_purpose"),
        sa.CheckConstraint("access_level IN ('public','enrolled','paid')", name="ck_course_media_access"),
        sa.UniqueConstraint("course_offering_id", "media_asset_id", name="uq_course_media_asset"),
    )
    op.create_index("ix_course_media_course_order", "course_media_assets", ["course_offering_id", "is_active", "display_order"])

    op.create_table(
        "product_media_assets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("learning_product_id", sa.Integer(), sa.ForeignKey("learning_products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("media_asset_id", sa.Integer(), sa.ForeignKey("media_assets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("purpose", sa.String(20), nullable=False, server_default="sample"),
        sa.Column("access_level", sa.String(20), nullable=False, server_default="public"),
        sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("purpose IN ('cover','gallery','promo','sample','lesson')", name="ck_product_media_purpose"),
        sa.CheckConstraint("access_level IN ('public','enrolled','paid')", name="ck_product_media_access"),
        sa.UniqueConstraint("learning_product_id", "media_asset_id", name="uq_product_media_asset"),
    )
    op.create_index("ix_product_media_product_order", "product_media_assets", ["learning_product_id", "is_active", "display_order"])

    for table in ("media_assets", "course_media_assets", "product_media_assets"):
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    op.drop_index("ix_product_media_product_order", table_name="product_media_assets")
    op.drop_table("product_media_assets")
    op.drop_index("ix_course_media_course_order", table_name="course_media_assets")
    op.drop_table("course_media_assets")
    op.drop_index("ix_media_assets_file_unique", table_name="media_assets")
    op.drop_index("ix_media_assets_active_type", table_name="media_assets")
    op.drop_table("media_assets")
