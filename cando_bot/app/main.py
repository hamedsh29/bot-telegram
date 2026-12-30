import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import SimpleEventIsolation

from app.services.fsm_storage import SQLAlchemyFSMStorage

from app.bot.handlers import router
from app.bot.broadcast import router as broadcast_router
from app.bot.media import router as media_router
from app.bot.language_tools import router as language_tools_router
from app.config import settings
from app.db.session import engine
from app.services.notification_worker import notification_worker_loop
from app.db.session import SessionFactory
from app.services.catalog import seed_catalog
from app.services.course_catalog_seed import seed_course_offerings


logger = logging.getLogger(__name__)


async def main() -> None:
    logging.basicConfig(
        level=getattr(logging, settings.bot_log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )
    logger.info("CANDO bot process starting; BOT_TOKEN configured=%s", bool(settings.bot_token))
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is not configured. Set it in the Railway service Variables.")

    bot = Bot(token=settings.bot_token)
    worker_task = None
    try:
        # Safe, idempotent bootstrap: reference catalog only; no personal records.
        async with SessionFactory() as session:
            await seed_catalog(session)
            course_seed_result = await seed_course_offerings(session)
        logger.info("Catalog bootstrap complete: %s", course_seed_result)

        me = await bot.get_me()
        logger.info("Telegram authentication successful; bot_id=%s", me.id)

        dp = Dispatcher(
            storage=SQLAlchemyFSMStorage(),
            events_isolation=SimpleEventIsolation(),
        )
        dp.include_router(language_tools_router)
        dp.include_router(media_router)
        dp.include_router(router)
        dp.include_router(broadcast_router)
        worker_task = asyncio.create_task(
            notification_worker_loop(bot),
            name="cando-notification-worker",
        )
        logger.info("Starting Telegram long polling.")
        await dp.start_polling(bot)
    except Exception:
        logger.exception("CANDO bot startup or polling failed.")
        raise
    finally:
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
