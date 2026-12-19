<p align="center">
  <a id="top"></a>
  <picture>
    <source media="(max-width: 576px) and (prefers-color-scheme: light)" srcset="docs/readme/compact-light.svg">
    <source media="(max-width: 576px)" srcset="docs/readme/compact.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/readme/cover-light.svg">
    <img src="docs/readme/cover.svg" alt="Portals Flip Bot — Мониторинг лотов Portals" width="100%">
  </picture>
</p>

<p align="center">
  <a href="#start"><img src="docs/readme/start-violet.svg" alt="Запуск" width="112"></a> &nbsp;
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/archive/refs/heads/main.zip"><img src="docs/readme/zip.svg" alt="Скачать ZIP" width="147"></a> &nbsp;
  <a href="https://rnsnwk-afk.github.io/portals-flip-bot/"><img src="docs/showcase/site.svg" alt="Обзор" width="115"></a>
</p>

<p align="center"><strong>Следит за новыми лотами NFT-подарков на Portals и присылает выгодные в личку</strong></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/aiogram-3.x-2CA5E0?logo=telegram&logoColor=white" alt="aiogram 3">
  <img src="https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-View_and_Reference-lightgrey" alt="View and Reference License"></a>
</p>

<p align="center">
  <a href="#stats">Статистика</a> · <a href="https://github.com/rnsnwk-afk/portals-flip-bot/discussions">Обсуждения</a> · <a href="https://github.com/rnsnwk-afk/portals-flip-bot/releases">Релизы</a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/portals-flip-bot/#flow"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/demo-light.svg"><img src="docs/showcase/demo.svg" alt="Лоты Portals → Сравнение → Оповещение" width="100%"></picture></a>
</p>

## <a><img src="docs/readme/portal.svg" width="35" alt="" align="absmiddle"></a>О проекте

Следит за новыми лотами на Portals и пишет тебе в личку, когда подарок выставлен
заметно дешевле **следующего по цене лота той же модели** (если других лотов этой
модели нет, сравнивает с коллекцией).

<a id="start"></a>

## <a><img src="docs/readme/terminal.svg" width="35" alt="" align="absmiddle"></a>Запуск

```bash
pip install -r requirements.txt
cp .env.example .env      # заполни BOT_TOKEN и ADMIN_IDS
python main.py
```

Потом напиши своему боту `/start`. Пока ты этого не сделаешь, Telegram не даст
боту написать тебе первым.

### Авторизация Portals (необязательно)
На 01.12.2026 поиск по Portals работает без авторизации. Если Portals начнёт
отвечать 401/403:
- **авто:** укажи `TG_API_ID` и `TG_API_HASH` (с my.telegram.org) и один раз
  выполни `python login.py`. Бот сам откроет мини-апп @portals с твоего аккаунта
  и будет обновлять токен раз в 30 минут;
- **вручную:** вставь в `PORTALS_AUTH` заголовок `Authorization: tma ...` из
  DevTools (web.telegram.org → @portals). Такой токен протухает.

## <a><img src="docs/readme/chart.svg" width="35" alt="" align="absmiddle"></a>Как ищутся сделки
1. Раз в `interval` секунд бот берёт 50 последних выставленных лотов.
2. Лоты дороже текущего флора коллекции (кэш 3 мин) сразу отбрасываются.
3. Для остальных ищет самый дешёвый **другой** лот коллекции (или модели в `/mode model`). Это «след. флор».
4. Уведомление приходит, если `скидка ≥ discount` и
   `след. флор × (1 − комиссия маркета) − цена ≥ profit` (по умолчанию Portals 5%, MRKT 2%).

При старте бот запоминает текущие лоты и не присылает по ним уведомления. Одна и та
же пара «лот + цена» не присылается дважды, даже после перезапуска.

## <a><img src="docs/readme/chat.svg" width="35" alt="" align="absmiddle"></a>Команды
`/status`, `/settings`, `/set discount|profit|minprice|maxprice|interval <число>`, `/fee mrkt 2`,
`/only Plush Pepe, Toy Bear`, `/all`, `/pause`, `/resume`

## <a><img src="docs/readme/tag.svg" width="35" alt="" align="absmiddle"></a>Новый маркет
Наследуй `markets/base.py:Market` (4 метода: `fetch_latest`, `cached_floor`,
`reference`, `buttons`) и добавь экземпляр в список `markets` в `main.py`. Сканер,
дедупликация и уведомления общие.

## <a><img src="docs/readme/book.svg" width="35" alt="" align="absmiddle"></a>Важно
API Portals неофициальный. Проверено вживую 01.12.2026:
- домен сменился с `portals-market.com` на `portal-market.com`;
- фильтр по названию коллекции больше не работает, вместо него `collection_ids=<uuid>`;
- при частых запросах API отвечает 429, поэтому между запросами пауза 0.7 с.

## <a><img src="docs/readme/chart.svg" width="35" alt="" align="absmiddle"></a>Арбитраж между маркетами
Раз в минуту бот сравнивает флоры одних и тех же коллекций на Portals и MRKT. Если
выгодно купить на одном маркете и продать на другом, присылает «🔁 Арбитраж A → B».

Профит = `флор на B × (1 − комиссия B) − цена на A − вывод с A − перевод`.
- Комиссии и стоимость вывода берутся из живых конфигов маркетов. На 01.12.2026:
  Portals — 2% и 0.45 TON, MRKT — 2% и 0.4 TON.
- `перевод` (`/set transfer`, по умолчанию 0.3 TON) — запас на передачу подарка в
  Telegram при заводе на другой маркет. Это оценка, а не проверенная цифра.
- Подарки с блокировкой передачи пропускаются.
- Коллекции, где за 24 часа меньше `minsales` продаж, отбрасываются: это неликвид.

Команды: `/arb on|off`, `/set arbprofit 0.5`, `/set transfer 0.3`, `/set minsales 5`.

---

<p align="center">
  <a href="https://t.me/cunemu"><img src="docs/readme/dm-violet.svg" alt="Написать в Telegram" width="222"></a>
</p>

<p align="center">
  <img src="docs/showcase/line.svg" alt="" width="100%">
</p>

<a id="stats"></a>

<details>
<summary><strong>Статистика проекта · языки, коммиты и календарь</strong></summary>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/stargazers"><img src="https://img.shields.io/github/stars/rnsnwk-afk/portals-flip-bot?style=flat&amp;label=%D0%B7%D0%B2%D1%91%D0%B7%D0%B4%D1%8B&amp;labelColor=202E3D&amp;color=bd99ff" alt="Звёзды GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/forks"><img src="https://img.shields.io/github/forks/rnsnwk-afk/portals-flip-bot?style=flat&amp;label=%D1%84%D0%BE%D1%80%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=bd99ff" alt="Форки GitHub"></a>
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/commits/main/"><img src="https://img.shields.io/github/last-commit/rnsnwk-afk/portals-flip-bot/main?style=flat&amp;label=%D0%BA%D0%BE%D0%BC%D0%BC%D0%B8%D1%82&amp;labelColor=202E3D&amp;color=bd99ff" alt="Последнее изменение в main"></a>
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/tree/main"><img src="https://img.shields.io/github/repo-size/rnsnwk-afk/portals-flip-bot?style=flat&amp;label=%D1%80%D0%B0%D0%B7%D0%BC%D0%B5%D1%80&amp;labelColor=202E3D&amp;color=bd99ff" alt="Размер репозитория"></a>
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/releases"><img src="https://img.shields.io/github/downloads/rnsnwk-afk/portals-flip-bot/total?style=flat&amp;label=%D0%B7%D0%B0%D0%B3%D1%80%D1%83%D0%B7%D0%BA%D0%B8&amp;labelColor=202E3D&amp;color=bd99ff" alt="Загрузки вложений релизов"></a>
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/actions"><img src="https://github.com/rnsnwk-afk/portals-flip-bot/actions/workflows/pages/pages-build-deployment/badge.svg" alt="Публикация сайта"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/portals-flip-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chart-light.svg"><img src="docs/showcase/chart.svg" alt="6 коммитов в main. Языки проекта — Python" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/portals-flip-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/grid-light.svg"><img src="docs/showcase/grid.svg" alt="Календарь активности. Активных дней — 2, рекорд подряд — 1" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/portals-flip-bot/#stats"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/events-light.svg"><img src="docs/showcase/events.svg" alt="Коммиты за последние 30 дней — 6" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/tree/main"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/terminal-light.svg"><img src="docs/showcase/terminal.svg" alt="Клонировать portals-flip-bot через Git" width="100%"></picture></a>
</p>

Данные на 19 декабря 2026 г. Учтены коммиты в [основной ветке](https://github.com/rnsnwk-afk/portals-flip-bot/commits/main/). Доли языков рассчитаны по объёму кода в GitHub Linguist.

<p align="center">
  <a href="https://rnsnwk-afk.github.io/portals-flip-bot/#stats">Статистика на сайте</a> · <a href="https://github.com/rnsnwk-afk/portals-flip-bot/activity">Активность</a> · <a href="https://github.com/rnsnwk-afk/portals-flip-bot/actions">Сборки</a> · <a href="https://github.com/rnsnwk-afk/portals-flip-bot/releases">Релизы</a>
</p>

</details>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chase-light.svg"><img src="docs/showcase/chase.svg" alt="Все проекты severom" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/portals-flip-bot/discussions"><img src="docs/showcase/discuss.svg" alt="Обсудить" width="133"></a> &nbsp; <a href="https://github.com/rnsnwk-afk/portals-flip-bot/releases/tag/showcase-2026.12"><img src="docs/showcase/assets.svg" alt="Оформление" width="161"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/">Портфолио</a> · <a href="https://github.com/rnsnwk-afk/portals-flip-bot/releases">Релизы</a> · <a href="LICENSE">Лицензия</a> · <a href="docs/showcase/README.md">Об оформлении</a>
</p>

<p align="center">
  <a href="#top"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/footer-light.svg"><img src="docs/showcase/footer.svg" alt="Наверх" width="100%"></picture></a>
</p>
