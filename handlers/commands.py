"""Admin commands. Only ADMIN_IDS can use the bot."""
import time

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from db import Database, Settings
from services.notifier import fmt
from services.arbitrage import Arbitrage
from services.scanner import Scanner

router = Router()

HELP = (
    "🤖 <b>Флип-бот NFT-подарков</b>\n"
    "Слежу за новыми лотами и пишу сюда, когда подарок выставлен заметно дешевле "
    "следующего по цене лота той же модели.\n\n"
    "/status — статистика\n"
    "/settings — текущие фильтры\n"
    "/set discount 15 — мин. скидка, %\n"
    "/set profit 0.5 — мин. профит после комиссии, TON\n"
    "/set minprice 1 · /set maxprice 100 — диапазон цены, TON\n"
    "/fee mrkt 2 — комиссия маркета при перепродаже, %\n"
    "/set interval 4 — пауза между опросами, сек\n"
    "/mode collection — сравнивать со след. лотом коллекции (по умолчанию)\n"
    "/mode model — со след. лотом той же модели (рискованнее)\n"
    "/only Plush Pepe, Toy Bear — следить только за этими коллекциями\n"
    "/all — снова все коллекции\n"
    "\n<b>Арбитраж между маркетами</b>\n"
    "/arb on|off — включить/выключить\n"
    "/set arbprofit 0.5 — мин. профит после всех расходов, TON\n"
    "/set transfer 0.3 — доп. расход на перевод подарка, TON\n"
    "/set minsales 5 — мин. продаж коллекции за 24ч\n\n"
    "/pause · /resume"
)


def setup(admin_ids: list[int]) -> None:
    router.message.filter(F.from_user.id.in_(set(admin_ids)))


def render_settings(s: Settings) -> str:
    only = ", ".join(s.only_collections) if s.only_collections else "все"
    return (
        "⚙️ <b>Фильтры</b>\n"
        f"Скидка от: <b>{fmt(s.min_discount)}%</b>\n"
        f"Профит от: <b>{fmt(s.min_profit)} TON</b>\n"
        f"Цена: <b>{fmt(s.min_price)}–{fmt(s.max_price)} TON</b>\n"
        "Комиссия: <b>" + ", ".join(f"{k} {fmt(v)}%" for k, v in s.fees.items()) + "</b>\n"
        f"Интервал: <b>{fmt(s.interval)} с</b>\n"
        f"Сравнение: <b>{'по модели' if s.mode == 'model' else 'по коллекции'}</b>\n"
        f"Коллекции: <b>{only}</b>\n"
        f"Арбитраж: <b>{'вкл' if s.arb else 'выкл'}</b>, профит от {fmt(s.arb_profit)} TON, "
        f"перевод {fmt(s.transfer_extra)} TON, продаж/24ч от {s.arb_min_sales}\n"
        f"Статус: <b>{'⏸ пауза' if s.paused else '▶️ работает'}</b>"
    )


@router.message(Command("start", "help"))
async def cmd_start(msg: Message, settings: Settings):
    await msg.answer(HELP + "\n\n" + render_settings(settings))


@router.message(Command("settings"))
async def cmd_settings(msg: Message, settings: Settings):
    await msg.answer(render_settings(settings))


@router.message(Command("arb"))
async def cmd_arb(msg: Message, command: CommandObject, settings: Settings, db: Database):
    arg = (command.args or "").strip().lower()
    if arg not in ("on", "off"):
        await msg.answer("Формат: /arb on или /arb off")
        return
    settings.arb = arg == "on"
    await db.save_settings(settings)
    await msg.answer("✅ Сохранено\n\n" + render_settings(settings))


@router.message(Command("status"))
async def cmd_status(msg: Message, scanner: Scanner, arbitrage: Arbitrage):
    parts = []
    for m in scanner.markets:
        st = scanner.stats[m.name]
        ago = f"{time.time() - st.last_poll:.0f} с назад" if st.last_poll else "ещё не было"
        up = (time.time() - st.started) / 3600
        parts.append(
            f"<b>{m.title}</b>\n"
            f"Аптайм: {up:.1f} ч · опросов: {st.polls} (последний {ago})\n"
            f"Новых лотов: {st.seen} · проверено: {st.checked} · сделок: {st.deals}\n"
            + (f"Лучший кандидат: {st.best[2]} (−{st.best[0]:.1f}%, {st.best[1]:+.2f} TON)\n"
               if st.best else "")
            + f"Ошибок: {st.errors}" + (f"\nПоследняя: <code>{st.last_error}</code>" if st.last_error else "")
        )
    a = arbitrage.stats
    if arbitrage.markets and len(arbitrage.markets) > 1:
        ago = f"{time.time() - a.last_round:.0f} с назад" if a.last_round else "ещё не было"
        parts.append(
            f"<b>Арбитраж</b>\nРаундов: {a.rounds} (последний {ago}) · кандидатов: "
            f"{a.candidates} · сделок: {a.deals} · ошибок: {a.errors}"
            + (f"\nЛучший в последнем раунде: {a.best[1]} ({a.best[0]:+.2f} TON)" if a.best else "")
        )
    await msg.answer("\n\n".join(parts))


@router.message(Command("set"))
async def cmd_set(msg: Message, command: CommandObject, settings: Settings, db: Database):
    args = (command.args or "").split()
    if len(args) != 2 or args[0].lower() not in Settings.ALIASES:
        await msg.answer("Формат: /set &lt;параметр&gt; &lt;число&gt;\nПараметры: "
                         + ", ".join(Settings.ALIASES))
        return
    try:
        value = float(args[1].replace(",", "."))
    except ValueError:
        await msg.answer("Значение должно быть числом")
        return
    if value < 0 or (args[0].lower() == "interval" and value < 1):
        await msg.answer("Недопустимое значение")
        return
    setattr(settings, Settings.ALIASES[args[0].lower()], value)
    await db.save_settings(settings)
    await msg.answer("✅ Сохранено\n\n" + render_settings(settings))


@router.message(Command("fee"))
async def cmd_fee(msg: Message, command: CommandObject, settings: Settings, db: Database):
    args = (command.args or "").lower().split()
    try:
        market, value = args[0], float(args[1].replace(",", "."))
        assert market in settings.fees and 0 <= value < 50
    except (IndexError, ValueError, AssertionError):
        await msg.answer("Формат: /fee &lt;маркет&gt; &lt;процент&gt;, маркеты: "
                         + ", ".join(settings.fees))
        return
    settings.fees = {**settings.fees, market: value}
    await db.save_settings(settings)
    await msg.answer("✅ Сохранено\n\n" + render_settings(settings))


@router.message(Command("mode"))
async def cmd_mode(msg: Message, command: CommandObject, settings: Settings, db: Database):
    mode = (command.args or "").strip().lower()
    if mode not in ("collection", "model"):
        await msg.answer("Формат: /mode collection или /mode model")
        return
    settings.mode = mode
    await db.save_settings(settings)
    await msg.answer("✅ Сохранено\n\n" + render_settings(settings))


@router.message(Command("only"))
async def cmd_only(msg: Message, command: CommandObject, settings: Settings, db: Database):
    names = [n.strip().lower() for n in (command.args or "").split(",") if n.strip()]
    if not names:
        await msg.answer("Пример: /only Plush Pepe, Toy Bear")
        return
    settings.only_collections = names
    await db.save_settings(settings)
    await msg.answer("✅ Сохранено\n\n" + render_settings(settings))


@router.message(Command("all"))
async def cmd_all(msg: Message, settings: Settings, db: Database):
    settings.only_collections = []
    await db.save_settings(settings)
    await msg.answer("✅ Слежу за всеми коллекциями")


@router.message(Command("pause", "resume"))
async def cmd_pause(msg: Message, command: CommandObject, settings: Settings, db: Database):
    settings.paused = command.command == "pause"
    await db.save_settings(settings)
    await msg.answer("⏸ На паузе" if settings.paused else "▶️ Продолжаю")
