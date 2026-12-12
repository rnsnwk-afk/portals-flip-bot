"""Single worker that sends deal alerts to admins, throttled to avoid flood control."""
import asyncio
import html
import logging
from dataclasses import dataclass

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from markets.base import Market

log = logging.getLogger(__name__)


@dataclass
class Notification:
    text: str
    buttons: list[tuple[str, str]]
    photo: str | None = None


def fmt(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".")


def render(m: Market, d) -> str:  # d: services.scanner.Deal
    l = d.listing
    e = html.escape
    attrs = []
    if l.model:
        rar = f" ({fmt(l.model_rarity / 10)}%)" if l.model_rarity is not None else ""
        attrs.append(f"Модель: <b>{e(l.model)}</b>{rar}")
    if l.backdrop:
        attrs.append(f"Фон: {e(l.backdrop)}")
    if l.symbol:
        attrs.append(f"Узор: {e(l.symbol)}")
    lines = [
        f"🔥 <b>Выгодный лот — {e(m.title)}</b>",
        f"🎁 <b>{e(l.title)}</b>",
        *attrs,
        "",
        f"💰 Цена: <b>{fmt(l.price)} TON</b>",
        f"📉 След. флор ({d.ref.kind}): {fmt(d.ref.price)} TON  (<b>−{d.discount:.1f}%</b>)",
    ]
    if l.collection_floor:
        lines.append(f"📊 Флор коллекции: {fmt(l.collection_floor)} TON")
    lines.append(f"💵 Профит после комиссии: <b>~{fmt(d.profit)} TON</b>")
    return "\n".join(lines)


async def _send_one(bot: Bot, chat_id: int, text: str, kb, photo: str | None) -> None:
    for attempt in range(3):
        try:
            if photo:
                try:
                    await bot.send_photo(chat_id, photo, caption=text, reply_markup=kb)
                    return
                except TelegramBadRequest as e:  # bad/unavailable image -> plain text
                    log.info("photo failed (%s), sending text", e)
            await bot.send_message(chat_id, text, reply_markup=kb,
                                   disable_web_page_preview=True)
            return
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            log.warning("admin %s заблокировал бота / не нажал /start", chat_id)
            return
        except Exception:
            log.exception("send to %s failed (attempt %d)", chat_id, attempt + 1)
            await asyncio.sleep(2)


async def notifier(bot: Bot, admin_ids: list[int], queue: asyncio.Queue) -> None:
    while True:
        n: Notification = await queue.get()
        try:
            kb = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text=t, url=u) for t, u in n.buttons
            ]]) if n.buttons else None
            for chat_id in admin_ids:
                await _send_one(bot, chat_id, n.text, kb, n.photo)
                await asyncio.sleep(1.05)
        finally:
            queue.task_done()
