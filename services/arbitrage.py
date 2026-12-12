"""Cross-market arbitrage: buy the floor on one market, sell at the floor on another.

Every `arb_interval` seconds:
1. fetch collection floors from every market (1 request per market);
2. estimate profit for each (buy market, sell market, collection):
       sell_floor * (1 - sell_fee) - buy_floor - buy_market.withdraw_fee - transfer_extra
3. for promising pairs, confirm with real lots: the cheapest *transferable* lot on the buy
   market (locked gifts can't be moved right away) and the cheapest lot on the sell market.
"""
import asyncio
import html
import logging
import time
from dataclasses import dataclass, field

from db import Database, Settings
from markets.base import CollectionInfo, Listing, Market
from services.notifier import Notification, fmt

log = logging.getLogger(__name__)


@dataclass
class ArbStats:
    rounds: int = 0
    candidates: int = 0
    deals: int = 0
    errors: int = 0
    last_round: float = 0.0
    last_error: str = ""
    best: tuple[float, str] | None = None  # (profit, description) of the last round
    started: float = field(default_factory=time.time)


@dataclass
class ArbDeal:
    buy_m: Market
    sell_m: Market
    lot: Listing
    sell_price: float
    profit: float
    sales_24h: int | None


def estimate(buy: float, sell: float, sell_fee: float, withdraw: float, extra: float) -> float:
    return sell * (1 - sell_fee / 100) - buy - withdraw - extra


def render_arb(d: ArbDeal, s: Settings) -> str:
    e = html.escape
    l = d.lot
    fee = s.fees.get(d.sell_m.name, 2.0)
    attrs = " · ".join(x for x in (l.model, l.backdrop, l.symbol) if x)
    lines = [
        f"🔁 <b>Арбитраж {e(d.buy_m.title)} → {e(d.sell_m.title)}</b>",
        f"🎁 <b>{e(l.title)}</b>" + (f"\n{e(attrs)}" if attrs else ""),
        "",
        f"🛒 Купить на {e(d.buy_m.title)}: <b>{fmt(l.price)} TON</b>",
        f"🏷 Флор на {e(d.sell_m.title)}: <b>{fmt(d.sell_price)} TON</b>",
        f"➖ Комиссия {fmt(fee)}%, вывод {fmt(d.buy_m.withdraw_fee)}, "
        f"перевод ~{fmt(s.transfer_extra)} TON",
        f"💵 Профит: <b>~{fmt(d.profit)} TON</b>",
    ]
    if d.sales_24h is not None:
        lines.append(f"📈 Продаж за 24ч: {d.sales_24h}")
    return "\n".join(lines)


class Arbitrage:
    def __init__(self, markets: list[Market], db: Database, settings: Settings,
                 queue: asyncio.Queue):
        self.markets = markets
        self.db = db
        self.settings = settings
        self.queue = queue
        self.stats = ArbStats()
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if len(self.markets) >= 2:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            s = self.settings
            if s.paused or not s.arb:
                await asyncio.sleep(5)
                continue
            try:
                await self._round()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.stats.errors += 1
                self.stats.last_error = repr(e)[:200]
                log.exception("arbitrage round failed")
            await asyncio.sleep(max(s.arb_interval, 20))

    async def _round(self) -> None:
        s = self.settings
        st = self.stats
        floors: dict[str, dict[str, CollectionInfo]] = {}
        for m in self.markets:
            floors[m.name] = await m.collections()
        # liquidity: take sales_24h from whichever market reports it
        sales = {}
        for infos in floors.values():
            for sn, i in infos.items():
                if i.sales_24h is not None:
                    sales[sn] = max(sales.get(sn, 0), i.sales_24h)

        candidates = []
        for buy_m in self.markets:
            for sell_m in self.markets:
                if buy_m is sell_m:
                    continue
                fee = s.fees.get(sell_m.name, 2.0)
                for sn, bi in floors[buy_m.name].items():
                    si = floors[sell_m.name].get(sn)
                    if not si or not (s.min_price <= bi.floor <= s.max_price):
                        continue
                    if s.only_collections and bi.title.lower() not in s.only_collections:
                        continue
                    if sales.get(sn, s.arb_min_sales) < s.arb_min_sales:
                        continue
                    p = estimate(bi.floor, si.floor, fee, buy_m.withdraw_fee, s.transfer_extra)
                    if p >= s.arb_profit:
                        candidates.append((p, buy_m, sell_m, bi, si, sales.get(sn)))
        candidates.sort(key=lambda c: c[0], reverse=True)
        st.rounds += 1
        st.last_round = time.time()
        st.candidates += len(candidates)
        st.best = None

        for p_est, buy_m, sell_m, bi, si, sales_24h in candidates[:10]:
            buy_lots = [l for l in await buy_m.cheapest(bi, 8) if l.transferable]
            sell_lots = await sell_m.cheapest(si, 2)
            if not buy_lots or not sell_lots:
                continue
            lot, sell_price = buy_lots[0], sell_lots[0].price
            fee = s.fees.get(sell_m.name, 2.0)
            profit = estimate(lot.price, sell_price, fee, buy_m.withdraw_fee, s.transfer_extra)
            desc = f"{bi.title} {buy_m.title}→{sell_m.title} {lot.price:.2f}→{sell_price:.2f}"
            if not st.best or profit > st.best[0]:
                st.best = (profit, desc)
            if profit < s.arb_profit:
                continue
            if await self.db.mark_notified("arb", f"{buy_m.name}:{sell_m.name}:{lot.id}", lot.price):
                st.deals += 1
                log.info("ARB %s profit %.2f", desc, profit)
                d = ArbDeal(buy_m, sell_m, lot, sell_price, profit, sales_24h)
                await self.queue.put(Notification(render_arb(d, s), buy_m.buttons(lot), lot.photo_url))
        log.info("Арбитраж: кандидатов %d, лучший: %s", len(candidates),
                 f"{st.best[1]} профит {st.best[0]:+.2f}" if st.best else "—")
