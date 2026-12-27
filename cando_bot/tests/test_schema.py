import asyncio
from importlib.util import find_spec

from sqlalchemy import create_engine, inspect
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.base import Base
from app.db import models  # noqa: F401
from app.services.catalog import PRODUCTS, DEPARTMENTS


def _assert_required_tables(tables: set[str]) -> None:
    assert {"users", "course_offerings", "learning_products", "product_orders", "invoices", "payments"} <= tables


def test_schema_creates_on_sqlite():
    """Exercise schema DDL even when the optional async SQLite driver is absent."""
    if find_spec("aiosqlite") is not None:
        async def create_async_schema():
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
                    tables = await conn.run_sync(lambda sync_conn: set(inspect(sync_conn).get_table_names()))
                return tables
            finally:
                await engine.dispose()

        tables = asyncio.run(create_async_schema())
    else:
        engine = create_engine("sqlite:///:memory:")
        try:
            Base.metadata.create_all(engine)
            tables = set(inspect(engine).get_table_names())
        finally:
            engine.dispose()

    _assert_required_tables(tables)


def test_catalog_separates_pack_from_courses():
    pack = next(item for item in PRODUCTS if item[0] == "CandoPack")
    assert pack[2] == "product"
    assert pack[-1] is True
    assert len(PRODUCTS) == 12
    assert len(DEPARTMENTS) == 10


def test_course_catalog_query_reads_operational_offerings_not_brand_products():
    from app.services.catalog import build_course_offerings_query

    statement = build_course_offerings_query(page=2, page_size=10, department_id=4)
    compiled = str(statement.compile(compile_kwargs={"literal_binds": True}))

    assert "course_offerings" in compiled
    assert "learning_products" not in compiled
    assert "course_offerings.is_active IS true" in compiled
    assert "course_offerings.department_id = 4" in compiled
    assert "LIMIT 10 OFFSET 10" in compiled
    assert "course_offerings.display_order" in compiled
