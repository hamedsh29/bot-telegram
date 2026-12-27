import asyncio

from app.db.session import SessionFactory, engine
from app.db.base import Base
from app.db import models  # noqa: F401
from app.services.catalog import seed_catalog


async def main() -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with SessionFactory() as session:
        await seed_catalog(session)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
