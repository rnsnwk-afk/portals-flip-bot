<div align="center">

# Portals Flip Bot

**Следит за новыми лотами NFT-подарков на Portals и присылает выгодные в личку**

![Python](https://img.shields.io/badge/Python%203.11+-3776AB?logo=python&logoColor=white)
![aiogram 3](https://img.shields.io/badge/aiogram%203-2CA5E0?logo=telegram&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

</div>

## О проекте

Следит за новыми лотами на Portals и пишет тебе в личку, когда подарок выставлен
заметно дешевле **следующего по цене лота той же модели** (если других лотов этой
модели нет, сравнивает с коллекцией).

## Запуск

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

## Как ищутся сделки
1. Раз в `interval` секунд бот берёт 50 последних выставленных лотов.
2. Лоты дороже текущего флора коллекции (кэш 3 мин) сразу отбрасываются.
3. Для остальных ищет самый дешёвый **другой** лот коллекции (или модели в `/mode model`). Это «след. флор».
4. Уведомление приходит, если `скидка ≥ discount` и
   `след. флор × (1 − комиссия маркета) − цена ≥ profit` (по умолчанию Portals 5%, MRKT 2%).

При старте бот запоминает текущие лоты и не присылает по ним уведомления. Одна и та
же пара «лот + цена» не присылается дважды, даже после перезапуска.

## Команды
`/status`, `/settings`, `/set discount|profit|minprice|maxprice|interval <число>`, `/fee mrkt 2`,
`/only Plush Pepe, Toy Bear`, `/all`, `/pause`, `/resume`

## Новый маркет
Наследуй `markets/base.py:Market` (4 метода: `fetch_latest`, `cached_floor`,
`reference`, `buttons`) и добавь экземпляр в список `markets` в `main.py`. Сканер,
дедупликация и уведомления общие.

## Важно
API Portals неофициальный. Проверено вживую 01.12.2026:
- домен сменился с `portals-market.com` на `portal-market.com`;
- фильтр по названию коллекции больше не работает, вместо него `collection_ids=<uuid>`;
- при частых запросах API отвечает 429, поэтому между запросами пауза 0.7 с.

## Арбитраж между маркетами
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

<p align="center">Автор: <b>severom</b> · нужен похожий бот? Пишите в Telegram <a href="https://t.me/cunemu"><b>@cunemu</b></a></p>
