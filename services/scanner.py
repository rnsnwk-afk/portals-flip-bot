"""Polls every market for new listings, finds underpriced ones, queues notifications."""
import asyncio
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass, field

from db import Database, Settings
from markets.base import AuthError, Listing, Market, RateLimited, Reference
from services.notifier import Notification, render

log = logging.getLogger(__name__)


@dataclass
class Deal:
    listing: Listing
    ref: Reference
    discount: float  # %
    profit: float    # TON after fee


@dataclass
class Stats:
    started: float = field(default_factory=time.time)
    polls: int = 0
    seen: int = 0
    checked: int = 0
    deals: int = 0
    errors: int = 0
    last_poll: float = 0.0
    last_error: str = ""
    # best candidate since last heartbeat, to see how close the market gets to the filters
    best: tuple[float, float, str] | None = None  # (discount %, profit TON, title)


class Seen:
    """Bounded memory of (lot, price) pairs already processed."""

    def __init__(self, maxlen: int = 20000):
        self.d: OrderedDict[tuple, None] = OrderedDict()
        self.maxlen = maxlen

    def add(self, key: tuple) -> bool:
        if key in self.d:
            return False
        self.d[key] = None
        if len(self.d) > self.maxlen:
            self.d.popitem(last=False)
        return True


def evaluate(l: Listing, ref: Reference, s: Settings) -> Deal | None:
    fee = s.fees.get(l.market, 5.0)
    if ref.price <= 0 or l.price >= ref.price:
        return None
    discount = (1 - l.price / ref.price) * 100
    profit = ref.price * (1 - fee / 100) - l.price
    if discount >= s.min_discount and profit >= s.min_profit:
        return Deal(l, ref, discount, profit)
    return None


class Scanner:
    def __init__(self, markets: list[Market], db: Database, settings: Settings,
                 queue: asyncio.Queue):
        self.markets = markets
        self.db = db
        self.settings = settings
        self.queue = queue
        self.stats = {m.name: Stats() for m in markets}
        self._tasks: list[asyncio.Task] = []

    def start(self) -> None:
        self._tasks = [asyncio.create_task(self._loop(m)) for m in self.markets]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _passes_filters(self, l: Listing) -> bool:
        s = self.settings
        if not (s.min_price <= l.price <= s.max_price):
            return False
        if s.only_collections and l.collection.lower() not in s.only_collections:
            return False
        return True

    async def _loop(self, m: Market) -> None:
        st = self.stats[m.name]
        seen = Seen()
        first = True
        backoff = 0.0
        last_beat, prev = time.time(), (0, 0, 0, 0)
        while True:
            if time.time() - last_beat >= 300:
                cur = (st.seen, st.checked, st.deals, st.errors)
                d = [c - p for c, p in zip(cur, prev)]
                best = (f"лучший: {st.best[2]} −{st.best[0]:.1f}%, профит {st.best[1]:+.2f} TON"
                        if st.best else "кандидатов не было")
                log.info("%s за 5 мин: новых %d, на флоре %d, сделок %d, ошибок %d; %s",
                         m.title, *d, best)
                last_beat, prev, st.best = time.time(), cur, None
            if self.settings.paused:
                await asyncio.sleep(2)
                continue
            try:
                lots = await m.fetch_latest(50)
                st.polls += 1
                st.last_poll = time.time()
                new = [l for l in lots if seen.add((l.id, l.price))]
                st.seen += len(new)
                if first:  # don't spam with what was already listed at startup
                    log.info("%s: стартовый снимок, %d лотов", m.title, len(new))
                    first = False
                else:
                    for l in new:
                        await self._check(m, l, st)
                backoff = 0.0
            except asyncio.CancelledError:
                raise
            except RateLimited:
                backoff = min(max(backoff * 2, 10), 300)
                st.errors += 1
                st.last_error = "429 rate limit"
                log.warning("%s: rate limit, жду %.0fс", m.title, backoff)
            except AuthError as e:
                backoff = 60
                st.errors += 1
                st.last_error = f"auth: {e}"
                log.error("%s: ошибка авторизации %s", m.title, e)
            except Exception as e:
                backoff = min(max(backoff * 2, 5), 120)
                st.errors += 1
                st.last_error = repr(e)[:200]
                log.exception("%s: ошибка опроса", m.title)
            await asyncio.sleep(max(self.settings.interval, 1.0) + backoff)

    async def _check(self, m: Market, l: Listing, st: Stats) -> None:
        if not self._passes_filters(l):
            return
        s = self.settings
        # quick pre-filter on cached floor: a real deal is always at/below the current
        # floor, so anything above it can't be one — skip the exact (costlier) check
        by_model = s.mode == "model"
        floor = await m.cached_floor(l, by_model)
        if floor and l.price > floor:
            return
        st.checked += 1
        ref = await m.reference(l, by_model)
        if not ref:
            return
        if ref.price > 0:
            disc = (1 - l.price / ref.price) * 100
            profit = ref.price * (1 - s.fees.get(m.name, 5.0) / 100) - l.price
            if not st.best or disc > st.best[0]:
                st.best = (disc, profit, f"{l.title} {l.price:.2f}→{ref.price:.2f}")
        deal = evaluate(l, ref, s)
        if deal and await self.db.mark_notified(m.name, l.id, l.price):
            st.deals += 1
            log.info("DEAL %s %s %.2f TON (-%.1f%%)", m.title, l.title, l.price, deal.discount)
            await self.queue.put(Notification(render(m, deal), m.buttons(l), l.photo_url))
