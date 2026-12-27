import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import SimpleEventIsolation

from app.services.fsm_storage import SQLAlchemyFSMStorage

from app.bot.handlers import router
from app.config import settings
from app.db.session import engine
from app.services.notification_worker import notification_worker_loop


async def main() -> None:
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is not configured. Copy .env.example to .env and set the token.")
    logging.basicConfig(level=getattr(logging, settings.bot_log_level.upper(), logging.INFO))
    bot = Bot(token=settings.bot_token)
    dp = Dispatcher(storage=SQLAlchemyFSMStorage(), events_isolation=SimpleEventIsolation())
    dp.include_router(router)
    worker_task = asyncio.create_task(notification_worker_loop(bot), name="cando-notification-worker")
    try:
        await dp.start_polling(bot)
    finally:
        worker_task.cancel()
        try:
            await worker_task
        except asyncio.CancelledError:
            pass
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
