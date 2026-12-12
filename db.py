"""SQLite storage: runtime settings + dedup of sent notifications."""
import json
import time
from dataclasses import asdict, dataclass, field, fields

import aiosqlite


@dataclass
class Settings:
    min_discount: float = 4.0    # % below the next-cheapest comparable lot
    min_profit: float = 0.3      # TON after market fee
    min_price: float = 0.0       # TON
    max_price: float = 1000.0    # TON
    # sale fees from the markets' live configs (2026-12-01): Portals 2%, MRKT 2%
    fees: dict[str, float] = field(default_factory=lambda: {"portals": 2.0, "mrkt": 2.0})
    # cross-market arbitrage
    arb: bool = True
    arb_profit: float = 0.5       # TON, min profit after all costs
    transfer_extra: float = 0.3   # TON, extra cost to move a gift besides the withdraw fee
    arb_min_sales: int = 5        # min sales in 24h for the collection (liquidity)
    arb_interval: float = 60.0    # seconds
    interval: float = 4.0        # seconds between polls
    paused: bool = False
    # "collection": compare with the next-cheapest lot of the whole collection (realistic
    # quick resale price); "model": with the next-cheapest of the same model (riskier —
    # model premiums are often illiquid)
    mode: str = "collection"
    only_collections: list[str] = field(default_factory=list)  # empty = all

    # user-facing key -> attribute
    ALIASES = {
        "discount": "min_discount",
        "profit": "min_profit",
        "minprice": "min_price",
        "maxprice": "max_price",
        "interval": "interval",
        "arbprofit": "arb_profit",
        "transfer": "transfer_extra",
        "minsales": "arb_min_sales",
    }


class Database:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self.conn = await aiosqlite.connect(self.path)
        await self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS notified (
                market TEXT NOT NULL, item_id TEXT NOT NULL, price REAL NOT NULL,
                created_at INTEGER NOT NULL,
                PRIMARY KEY (market, item_id, price)
            );
            """
        )
        # keep dedup table small: only old rows, scoped by time
        await self.conn.execute(
            "DELETE FROM notified WHERE created_at < ?", (int(time.time()) - 7 * 86400,)
        )
        await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()

    async def load_settings(self) -> Settings:
        s = Settings()
        async with self.conn.execute("SELECT key, value FROM settings") as cur:
            stored = {k: json.loads(v) async for k, v in cur}
        for f in fields(s):
            if f.name in stored:
                setattr(s, f.name, stored[f.name])
        return s

    async def save_settings(self, s: Settings) -> None:
        await self.conn.executemany(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [(k, json.dumps(v)) for k, v in asdict(s).items()],
        )
        await self.conn.commit()

    async def mark_notified(self, market: str, item_id: str, price: float) -> bool:
        """Atomic: True only for the first caller for this (lot, price)."""
        cur = await self.conn.execute(
            "INSERT OR IGNORE INTO notified(market, item_id, price, created_at) VALUES(?,?,?,?)",
            (market, item_id, price, int(time.time())),
        )
        await self.conn.commit()
        return cur.rowcount == 1
