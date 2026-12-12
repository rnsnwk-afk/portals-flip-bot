"""Common market interface. To add a market: subclass Market and register it in main.py."""
import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


def short_name(collection: str) -> str:
    """Market-independent collection key: "Durov's Cap" -> "durovscap"."""
    return "".join(ch for ch in collection if ch.isalnum()).lower()


def parse_ts(value) -> float | None:
    """ISO date -> epoch seconds; None for empty / year-1 placeholders."""
    if not value or str(value).startswith("0001"):
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


class AuthError(Exception):
    pass


class RateLimited(Exception):
    pass


class Pacer:
    """Keeps at least `gap` seconds between requests to one market."""

    def __init__(self, gap: float):
        self.gap = gap
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def wait(self) -> None:
        async with self._lock:
            delay = self._last + self.gap - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()


@dataclass
class Listing:
    market: str
    id: str
    collection: str          # "Toy Bear"
    number: int | None       # 41771
    price: float             # TON
    collection_id: str | None = None
    model: str | None = None
    model_rarity: float | None = None   # per mille
    backdrop: str | None = None
    symbol: str | None = None
    collection_floor: float | None = None
    photo_url: str | None = None
    slug: str | None = None   # "ToyBear-41771" if the market gives it
    locked_until: float | None = None  # epoch; gift can't be withdrawn/transferred before

    @property
    def transferable(self) -> bool:
        return not self.locked_until or self.locked_until <= time.time()

    @property
    def title(self) -> str:
        return f"{self.collection} #{self.number}" if self.number else self.collection

    @property
    def nft_link(self) -> str | None:
        """Public Telegram link for the gift, e.g. t.me/nft/ToyBear-41771."""
        if self.slug:
            return f"https://t.me/nft/{self.slug}"
        if not self.number:
            return None
        slug = "".join(ch for ch in self.collection if ch.isalnum())
        return f"https://t.me/nft/{slug}-{self.number}"


@dataclass
class CollectionInfo:
    short: str               # short_name(), the cross-market key
    title: str
    key: str                 # what this market filters by (id or name)
    floor: float
    sales_24h: int | None = None


@dataclass
class Reference:
    """What we compare a listing against: the cheapest *other* comparable lot."""
    price: float
    kind: str  # "модель" | "коллекция"


class Market(ABC):
    name: str = "base"
    title: str = "Base"
    withdraw_fee: float = 0.5  # TON to take a gift out of the market (overridden from live config)

    async def setup(self) -> None:
        """Optional: load live config (fees etc.)."""

    @abstractmethod
    async def collections(self) -> dict[str, CollectionInfo]:
        """All collections with floors, keyed by short_name."""

    @abstractmethod
    async def cheapest(self, info: CollectionInfo, n: int = 5) -> list[Listing]:
        """Cheapest listed lots of a collection, price ascending."""

    @abstractmethod
    async def fetch_latest(self, limit: int = 50) -> list[Listing]:
        """Most recently listed / repriced lots, newest first."""

    @abstractmethod
    async def cached_floor(self, listing: Listing, by_model: bool) -> float | None:
        """Cheap (cached) floor estimate for a quick pre-filter."""

    @abstractmethod
    async def reference(self, listing: Listing, by_model: bool) -> Reference | None:
        """Exact check: cheapest *other* lot in the collection (or of the same model)."""

    @abstractmethod
    def buttons(self, listing: Listing) -> list[tuple[str, str]]:
        """(text, url) pairs for the notification keyboard."""

    async def close(self) -> None:
        pass
