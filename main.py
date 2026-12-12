import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from config import load_config
from db import Database
from handlers import commands
from markets.base import Market
from markets.mrkt import MrktMarket
from markets.portals import PortalsMarket
from services.notifier import notifier
from services.portals_auth import PortalsAuth
from services.arbitrage import Arbitrage
from services.scanner import Scanner
from services.tg_session import TgSession

log = logging.getLogger("main")


async def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()

    db = Database(cfg.db_path)
    await db.connect()
    settings = await db.load_settings()

    tg = None
    if cfg.tg_api_id and cfg.tg_api_hash:
        tg = TgSession(cfg.tg_api_id, cfg.tg_api_hash, cfg.tg_session,
                       cfg.tg_session_string, cfg.tg_device)
        await tg.start()

    markets: list[Market] = [PortalsMarket(PortalsAuth(cfg.portals_auth, tg))]
    if cfg.mrkt_token or tg:
        markets.append(MrktMarket(cfg.mrkt_token, tg))
    else:
        log.warning("MRKT выключен: нужен MRKT_TOKEN или TG_API_ID/TG_API_HASH + login.py")

    for m in markets:
        await m.setup()

    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    queue: asyncio.Queue = asyncio.Queue(maxsize=500)
    scanner = Scanner(markets, db, settings, queue)
    arbitrage = Arbitrage(markets, db, settings, queue)

    commands.setup(cfg.admin_ids)
    dp = Dispatcher(db=db, settings=settings, scanner=scanner, arbitrage=arbitrage)
    dp.include_router(commands.router)

    scanner.start()
    arbitrage.start()
    notify_task = asyncio.create_task(notifier(bot, cfg.admin_ids, queue))
    try:
        await dp.start_polling(bot)
    finally:
        notify_task.cancel()
        await scanner.stop()
        await arbitrage.stop()
        for m in markets:
            await m.close()
        if tg:
            await tg.stop()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
