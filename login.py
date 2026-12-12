"""One-time interactive login of your Telegram account (needed for auto-refreshing the Portals token)."""
import asyncio

from pyrogram import Client

from config import load_config


async def main():
    cfg = load_config()
    async with Client(cfg.tg_session, api_id=cfg.tg_api_id, api_hash=cfg.tg_api_hash) as c:
        me = await c.get_me()
        print(f"Готово, вошли как {me.first_name} (id {me.id}). Сессия: {cfg.tg_session}.session")


if __name__ == "__main__":
    asyncio.run(main())
