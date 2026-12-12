"""Telegram *user* session (kurigram) used to open marketplace mini apps and get initData.

Markets authenticate via the mini app's initData, which only a real user account can obtain.
Run `python login.py` once to create the session file.
"""
import asyncio
import logging
from urllib.parse import unquote

log = logging.getLogger(__name__)


class TgSession:
    def __init__(self, api_id: int, api_hash: str, session: str,
                 session_string: str = "", device: dict | None = None):
        self.api_id, self.api_hash, self.session = api_id, api_hash, session
        self.session_string = session_string
        self.device = device or {}
        self._client = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        from pyrogram import Client  # kurigram

        extra = {"session_string": self.session_string} if self.session_string else {}
        self._client = Client(self.session, api_id=self.api_id, api_hash=self.api_hash,
                              no_updates=True, **self.device, **extra)
        await self._client.connect()
        try:
            await self._client.get_me()
        except Exception:
            raise SystemExit("Сессия Telegram не авторизована — запусти `python login.py`")

    async def stop(self) -> None:
        if self._client:
            await self._client.disconnect()

    async def init_data(self, bot: str, short_name: str, platform: str = "android") -> str:
        """URL-decoded tgWebAppData for the bot's mini app."""
        from pyrogram.raw.functions.messages import RequestAppWebView
        from pyrogram.raw.types import InputBotAppShortName, InputUser

        async with self._lock:
            peer = await self._client.resolve_peer(bot)
            web_view = await self._client.invoke(
                RequestAppWebView(
                    peer=peer,
                    app=InputBotAppShortName(
                        bot_id=InputUser(user_id=peer.user_id, access_hash=peer.access_hash),
                        short_name=short_name,
                    ),
                    platform=platform,
                )
            )
        return unquote(web_view.url.split("tgWebAppData=", 1)[1].split("&tgWebAppVersion", 1)[0])
