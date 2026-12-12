"""TG MRKT (@mrkt, tgmrkt.io) — unofficial API of the mini app.

Checked against the web bundle on 2026-12-01:
- POST /api/v1/auth {"data": initData} -> {"token": ...}; sent as raw `Authorization: <token>`
  (without a token the API answers 404, not 401).
- POST /api/v1/gifts/saling — listings, count <= 20, cursor pagination, ordering
  None|Price|ModelRarity|BackgroundRarity|SymbolRarity|Number.
- GET /api/v1/gifts/collections, POST /api/v1/gifts/models {"collections": [...]}
  -> items with floorPriceNanoTons. All prices are nanoTON.
"""
import asyncio
import logging
import time

from curl_cffi.requests import AsyncSession

from markets.base import (AuthError, CollectionInfo, Listing, Market, Pacer, RateLimited,
                          Reference, parse_ts, short_name)
from services.tg_session import TgSession

log = logging.getLogger(__name__)

API = "https://api.tgmrkt.io/api/v1/"
HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Origin": "https://cdn.tgmrkt.io",
    "Referer": "https://cdn.tgmrkt.io/",
}
NANO = 1e9
FLOOR_TTL = 180
MIN_GAP = 0.7
EMPTY_FILTERS = {
    "collectionNames": [], "modelNames": [], "backdropNames": [], "symbolNames": [],
    "minPrice": None, "maxPrice": None, "number": None, "query": None,
}


def _ton(x) -> float | None:
    try:
        return float(x) / NANO
    except (TypeError, ValueError):
        return None


def _first(d: dict, *keys):
    for k in keys:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


class MrktMarket(Market):
    name = "mrkt"
    title = "MRKT"

    def __init__(self, static_token: str = "", tg: TgSession | None = None):
        if not static_token and not tg:
            raise ValueError("MRKT нужен MRKT_TOKEN или TG_API_ID/TG_API_HASH")
        self.tg = tg
        self._token = static_token
        self._auth_lock = asyncio.Lock()
        self._auth_at = 0.0
        self.http = AsyncSession(impersonate="chrome", timeout=15)
        self._pacer = Pacer(MIN_GAP)
        self._coll_floors: tuple[float, dict[str, float]] = (0.0, {})
        self._model_floors: dict[str, tuple[float, dict[str, float]]] = {}
        self._floor_lock = asyncio.Lock()

    async def close(self) -> None:
        await self.http.close()

    # --- http ----------------------------------------------------------------

    async def _login(self) -> None:
        if not self.tg:
            raise AuthError("MRKT_TOKEN протух — обнови его или включи авто-вход через TG_API_ID")
        async with self._auth_lock:
            if time.time() - self._auth_at < 30:
                return
            init = await self.tg.init_data("mrkt", "app", "android")
            await self._pacer.wait()
            r = await self.http.post(API + "auth", json={"data": init}, headers=HEADERS)
            token = r.json().get("token") if r.status_code == 200 else None
            if not token:
                raise AuthError(f"MRKT auth HTTP {r.status_code}: {r.text[:150]}")
            self._token, self._auth_at = token, time.time()
            log.info("MRKT: токен обновлён")

    async def _req(self, method: str, path: str, body: dict | None = None,
                   retry_auth: bool = True, retry_429: int = 2):
        if not self._token:
            await self._login()
        await self._pacer.wait()
        r = await self.http.request(method, API + path, json=body,
                                    headers={**HEADERS, "Authorization": self._token})
        # MRKT answers 404 to unauthenticated calls
        if r.status_code in (401, 403, 404):
            if retry_auth and self.tg:
                self._auth_at = 0
                await self._login()
                return await self._req(method, path, body, False, retry_429)
            raise AuthError(f"HTTP {r.status_code}")
        if r.status_code == 429:
            if retry_429 > 0:
                await asyncio.sleep(3 * (3 - retry_429))
                return await self._req(method, path, body, retry_auth, retry_429 - 1)
            raise RateLimited()
        r.raise_for_status()
        return r.json()

    # --- parsing -------------------------------------------------------------

    def _parse(self, g: dict) -> Listing:
        coll_key = g.get("collectionName") or ""
        title = _first(g, "collectionTitle", "title") or coll_key
        number = g.get("number")
        slug = g.get("name") if "-" in str(g.get("name", "")) else None  # "MythMask-144787"
        price = _ton(g.get("salePrice"))
        if price is None:
            raise ValueError("no salePrice")
        return Listing(
            market=self.name,
            id=str(g["id"]),
            collection=title,
            collection_id=coll_key,  # MRKT filters by collectionName
            number=int(number) if number else None,
            price=price,
            model=g.get("modelName"),
            model_rarity=_first(g, "modelRarityPerMille", "modelRarity"),
            backdrop=g.get("backdropName"),
            symbol=g.get("symbolName"),
            photo_url=_first(g, "imageUrl", "photoUrl") or (
                f"https://nft.fragment.com/gift/{slug.lower()}.large.jpg" if slug else None),
            slug=slug,
            locked_until=parse_ts(g.get("nextTransferDate")),
        )

    async def _saling(self, count: int = 20, cursor: str = "", **filters) -> tuple[list[Listing], str]:
        body = {**EMPTY_FILTERS, "ordering": "None", "lowToHigh": False,
                "count": count, "cursor": cursor, **filters}
        data = await self._req("POST", "gifts/saling", body)
        out = []
        for g in data.get("gifts") or []:
            try:
                out.append(self._parse(g))
            except (KeyError, TypeError, ValueError) as e:
                log.debug("mrkt skip %s: %s", g.get("id"), e)
        return out, data.get("cursor") or ""

    # --- floors (cached) -----------------------------------------------------

    async def _collection_floors(self) -> dict[str, float]:
        ts, floors = self._coll_floors
        if time.time() - ts > FLOOR_TTL:
            data = await self._req("GET", "gifts/collections")
            items = data if isinstance(data, list) else data.get("collections") or []
            floors = {}
            for c in items:
                p = _ton(c.get("floorPriceNanoTons"))
                if c.get("name") and p:
                    floors[c["name"]] = p
            self._coll_floors = (time.time(), floors)
        return floors

    async def _models_floors(self, coll_key: str) -> dict[str, float]:
        ts, floors = self._model_floors.get(coll_key, (0.0, {}))
        if time.time() - ts > FLOOR_TTL:
            data = await self._req("POST", "gifts/models", {"collections": [coll_key]})
            items = data if isinstance(data, list) else data.get("models") or []
            floors = {}
            for m in items:
                p = _ton(m.get("floorPriceNanoTons"))
                if m.get("modelName") and p:
                    floors[m["modelName"].lower()] = p
            self._model_floors[coll_key] = (time.time(), floors)
        return floors

    # --- Market interface ----------------------------------------------------

    async def setup(self) -> None:
        try:
            cfg = {c.get("key"): c.get("value") for c in await self._req("GET", "configs")}
            self.withdraw_fee = int(cfg.get("ReturnGiftPrice") or 4e8) / NANO
            log.info("MRKT: комиссия %s, вывод подарка %s TON", cfg.get("SalesFee"),
                     self.withdraw_fee)
        except Exception as e:
            self.withdraw_fee = 0.4
            log.warning("MRKT config: %s", e)

    async def collections(self) -> dict[str, CollectionInfo]:
        out = {}
        data = await self._req("GET", "gifts/collections")
        for c in data if isinstance(data, list) else []:
            floor = _ton(c.get("floorPriceNanoTons"))
            if c.get("name") and floor:
                sn = short_name(c["name"])
                out[sn] = CollectionInfo(sn, c.get("title") or c["name"], c["name"], floor)
        self._coll_floors = (time.time(), {i.key: i.floor for i in out.values()})
        return out

    async def cheapest(self, info: CollectionInfo, n: int = 5) -> list[Listing]:
        lots, _ = await self._saling(n, collectionNames=[info.key], ordering="Price",
                                     lowToHigh=True)
        return [l for l in lots if l.collection_id == info.key]

    async def fetch_latest(self, limit: int = 40) -> list[Listing]:
        lots, cursor = await self._saling(20)
        if limit > 20 and cursor:
            more, _ = await self._saling(20, cursor)
            lots += more
        return lots

    async def cached_floor(self, listing: Listing, by_model: bool) -> float | None:
        async with self._floor_lock:
            if by_model and listing.model:
                f = (await self._models_floors(listing.collection_id)).get(listing.model.lower())
                if f:
                    return f
            floor = (await self._collection_floors()).get(listing.collection_id)
        listing.collection_floor = listing.collection_floor or floor
        return floor

    async def reference(self, listing: Listing, by_model: bool) -> Reference | None:
        if not listing.collection_id:
            return None
        base = {"collectionNames": [listing.collection_id], "ordering": "Price", "lowToHigh": True}
        if by_model and listing.model:
            lots, _ = await self._saling(5, **base, modelNames=[listing.model])
            others = [l.price for l in lots if l.id != listing.id
                      and l.collection_id == listing.collection_id and l.model == listing.model]
            if others:
                return Reference(min(others), "модель")
        lots, _ = await self._saling(5, **base)
        others = [l.price for l in lots
                  if l.id != listing.id and l.collection_id == listing.collection_id]
        return Reference(min(others), "коллекция") if others else None

    def buttons(self, listing: Listing) -> list[tuple[str, str]]:
        btns = [("🛒 Открыть MRKT", "https://t.me/mrkt/app")]
        if listing.nft_link:
            btns.append(("🎁 Подарок", listing.nft_link))
        return btns
