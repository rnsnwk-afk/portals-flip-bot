"""Portals auth token ("tma <initData>"). Optional: public search works without it.

- static: PORTALS_AUTH from .env (copied from browser devtools). Expires.
- auto: via TgSession (opens @portals mini app), refreshed every 30 min.
"""
import asyncio
import logging
import time

from services.tg_session import TgSession

log = logging.getLogger(__name__)

REFRESH_EVERY = 30 * 60


class PortalsAuth:
    def __init__(self, static_token: str = "", tg: TgSession | None = None):
        self._token = static_token
        self.tg = tg
        self._fetched_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def auto(self) -> bool:
        return self.tg is not None

    async def get(self) -> str:
        if self.auto and self._token and time.time() - self._fetched_at > REFRESH_EVERY:
            await self.refresh()
        return self._token

    async def refresh(self) -> None:
        if not self.auto:
            log.warning("Portals требует авторизацию — укажи PORTALS_AUTH или TG_API_ID/HASH")
            return
        async with self._lock:
            if time.time() - self._fetched_at < 30:
                return
            self._token = "tma " + await self.tg.init_data("portals", "market", "desktop")
            self._fetched_at = time.time()
            log.info("Portals: токен обновлён")
