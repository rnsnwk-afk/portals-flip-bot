"""Portals Marketplace — unofficial API used by the mini app.

Endpoints come from the community lib bleach-hub/portalsmp, checked live on 2026-12-01.
Old domain portals-market.com is dead; the API now lives on portal-market.com.
Not documented officially and may change.
"""
import asyncio
import logging
import time
from urllib.parse import quote_plus

from curl_cffi.requests import AsyncSession

from markets.base import (AuthError, CollectionInfo, Listing, Market, Pacer, RateLimited,
                          Reference, parse_ts, short_name)
from services.portals_auth import PortalsAuth

log = logging.getLogger(__name__)

BASE = "https://portal-market.com"
API = BASE + "/api/"
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    "Origin": BASE,
    "Referer": BASE + "/",
}
FLOOR_TTL = 180    # seconds to cache per-collection model floors
MIN_GAP = 0.7      # seconds between any two requests (Portals 429s on bursts)


def _f(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _price_map(raw) -> dict[str, float]:
    """Tolerant parse: {"Wizard": "60"} or [{"name": "Wizard", "floor_price": "60"}]."""
    out: dict[str, float] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            p = _f(v.get("floor_price") or v.get("price")) if isinstance(v, dict) else _f(v)
            if p is not None:
                out[k.lower()] = p
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict):
                name = item.get("name") or item.get("value")
                p = _f(item.get("floor_price") or item.get("price"))
                if name and p is not None:
                    out[name.lower()] = p
    return out


class PortalsMarket(Market):
    name = "portals"
    title = "Portals"

    def __init__(self, auth: PortalsAuth):
        self.auth = auth
        self.http = AsyncSession(impersonate="chrome", timeout=15)
        self._floors: dict[str, tuple[float, dict[str, float]]] = {}  # short -> (ts, models)
        self._floor_locks: dict[str, asyncio.Lock] = {}
        self._pacer = Pacer(MIN_GAP)

    async def close(self) -> None:
        await self.http.close()

    async def _get(self, path: str, query: str = "", retry_auth: bool = True,
                   retry_429: int = 2) -> dict:
        await self._pacer.wait()
        headers = dict(HEADERS)
        token = await self.auth.get()
        if token:
            headers["Authorization"] = token
        r = await self.http.get(API + path + (f"?{query}" if query else ""), headers=headers)
        if r.status_code in (401, 403):
            if retry_auth and self.auth.auto:
                await self.auth.refresh()
                return await self._get(path, query, retry_auth=False, retry_429=retry_429)
            raise AuthError(f"HTTP {r.status_code}")
        if r.status_code == 429:
            if retry_429 > 0:
                await asyncio.sleep(3 * (3 - retry_429))
                return await self._get(path, query, retry_auth, retry_429 - 1)
            raise RateLimited()
        r.raise_for_status()
        return r.json()

    # --- parsing -------------------------------------------------------------

    def _parse(self, nft: dict) -> Listing:
        attrs = {a.get("type"): a for a in nft.get("attributes") or []}
        model = attrs.get("model", {})
        return Listing(
            market=self.name,
            id=str(nft["id"]),
            collection=nft.get("name", "?"),
            collection_id=nft.get("collection_id"),
            number=nft.get("external_collection_number"),
            price=float(nft["price"]),
            model=model.get("value"),
            model_rarity=_f(model.get("rarity_per_mille")),
            backdrop=attrs.get("backdrop", {}).get("value"),
            symbol=attrs.get("symbol", {}).get("value"),
            collection_floor=_f(nft.get("floor_price")),
            photo_url=nft.get("photo_url"),
            slug=nft.get("tg_id") if "-" in str(nft.get("tg_id", "")) else None,
            locked_until=parse_ts(nft.get("unlocks_at")),
        )

    async def _search(self, sort: str, limit: int, collection_id: str | None = None,
                      model: str | None = None) -> list[Listing]:
        # NB: filter_by_collections (by name) is ignored by the API now; collection_ids works
        q = f"offset=0&limit={limit}&sort_by={sort}"
        if collection_id:
            q += f"&collection_ids={collection_id}"
        if model:
            q += f"&filter_by_models={quote_plus(model)}"
        q += "&status=listed"
        data = await self._get("nfts/search", q)
        out = []
        for nft in data.get("results") or []:
            try:
                out.append(self._parse(nft))
            except (KeyError, TypeError, ValueError) as e:
                log.debug("skip unparsable nft %s: %s", nft.get("id"), e)
        return out

    # --- Market interface ----------------------------------------------------

    async def setup(self) -> None:
        try:
            cfg = await self._get("market/config")
            self.withdraw_fee = float(cfg.get("withdrawal_fee") or 0.45)
            log.info("Portals: комиссия %s, вывод подарка %s TON",
                     cfg.get("commission"), self.withdraw_fee)
        except Exception as e:
            self.withdraw_fee = 0.45
            log.warning("Portals config: %s", e)

    async def collections(self) -> dict[str, CollectionInfo]:
        data = await self._get("collections", "limit=200")
        out = {}
        for c in data.get("collections") or []:
            floor = _f(c.get("floor_price"))
            if c.get("id") and floor:
                sn = c.get("short_name") or short_name(c.get("name", ""))
                out[sn] = CollectionInfo(sn, c.get("name", sn), c["id"], floor,
                                         c.get("sales_24h_count"))
        return out

    async def cheapest(self, info: CollectionInfo, n: int = 5) -> list[Listing]:
        lots = await self._search("price+asc", n, info.key)
        return [l for l in lots if l.collection_id == info.key]

    async def fetch_latest(self, limit: int = 50) -> list[Listing]:
        return await self._search("listed_at+desc", limit)

    async def cached_floor(self, listing: Listing, by_model: bool) -> float | None:
        if not by_model or not listing.model:
            return listing.collection_floor
        sn = short_name(listing.collection)
        lock = self._floor_locks.setdefault(sn, asyncio.Lock())
        async with lock:
            cached = self._floors.get(sn)
            if not cached or time.time() - cached[0] > FLOOR_TTL:
                try:
                    data = await self._get("collections/filters", f"short_names={sn}")
                    root = data.get("collections") or data.get("floor_prices") or {}
                    raw = root.get(sn) or {}
                    self._floors[sn] = (time.time(), _price_map(raw.get("models")))
                except (AuthError, RateLimited):
                    raise
                except Exception as e:  # don't kill the scan because of one collection
                    log.warning("floors %s: %s", sn, e)
                    self._floors[sn] = (time.time(), {})
                cached = self._floors[sn]
        return cached[1].get(listing.model.lower()) or listing.collection_floor

    async def reference(self, listing: Listing, by_model: bool) -> Reference | None:
        if not listing.collection_id:
            return None  # without it the search isn't scoped to the collection
        if by_model and listing.model:
            lots = await self._search("price+asc", 5, listing.collection_id, listing.model)
            others = [l.price for l in lots if l.id != listing.id
                      and l.collection_id == listing.collection_id and l.model == listing.model]
            if others:
                return Reference(min(others), "модель")
        lots = await self._search("price+asc", 5, listing.collection_id)
        others = [l.price for l in lots
                  if l.id != listing.id and l.collection_id == listing.collection_id]
        return Reference(min(others), "коллекция") if others else None

    def buttons(self, listing: Listing) -> list[tuple[str, str]]:
        btns = [("🛒 Открыть Portals", "https://t.me/portals/market")]
        if listing.nft_link:
            btns.append(("🎁 Подарок", listing.nft_link))
        return btns
