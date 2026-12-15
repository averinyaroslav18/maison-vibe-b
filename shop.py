# -*- coding: utf-8 -*-
"""
MAISON SHOP — бот для оплаты звёздами (Telegram Stars).

Работает на том же сервере Render, что и курс-бот (запускается из bot.py),
поэтому второй сервер не нужен. Включается, когда в Render есть переменная SHOP_TOKEN.

Что продаём (цены — в content.py):
  🎓 Доступ к MAISON VIBE навсегда — после оплаты бот сразу выдаёт ключ.
  🔎 Парсер MaisonCode навсегда — после оплаты бот присылает файл парсера,
     спрашивает имя аккаунта и сам выдаёт ключ на это имя (см. mc_license.py).
     Файл парсера: просто пришли .exe боту оплаты со своего аккаунта — он запомнит.

Команды владельца в этом боте:
  /givekey 123456789         — бесплатный ключ к курсу для человека с этим ID
  /refund 123456789 ЧЕК      — вернуть звёзды (ЧЕК есть в уведомлении о покупке)
  Ответ (свайп влево) на сообщение с 🆔 — уходит этому человеку.
"""
import os
import re
import html
import logging
import io
import json
import threading
import time

import requests

import telebot
from telebot import types

import content as C
import keys
import mc_license

TOKEN = os.environ.get("SHOP_TOKEN", "").strip()
bot = telebot.TeleBot(TOKEN, parse_mode="HTML") if TOKEN else None

PRODUCTS = {
    "course": {
        "title": "MAISON VIBE — доступ навсегда",
        "desc": "Курс с нуля, промты против ИИ-слопа, топ-20 инструментов и всё остальное в @{courses}. Навсегда.",
        "price": C.COURSE_PRICE,
        "usd": C.COURSE_USD,
        "what": "ключ к курсам",
        "btn": f"🎓 Доступ к курсам — ${C.COURSE_USD}",
    },
    "parser": {
        "title": "Парсер MaisonCode — навсегда",
        "desc": "Программа для поиска клиентов. Ключ привязывается к имени твоего аккаунта. Навсегда.",
        "price": C.PARSER_PRICE,
        "usd": C.PARSER_USD,
        "what": "файл парсера и ключ",
        "btn": f"🔎 Парсер MaisonCode — ${C.PARSER_USD}",
    },
}

ID_RE = re.compile(r"🆔\s*(\d+)")

# ----------------------------------------------------------------- крипта (@CryptoBot → Crypto Pay)
CRYPTO_TOKEN = os.environ.get("CRYPTO_PAY_TOKEN", "").strip()
CRYPTO_API = "https://pay.crypt.bot/api/"
CRYPTO_ASSETS = "USDT,TON,BTC,ETH,LTC,BNB,TRX,USDC"


def crypto_call(method, **params):
    r = requests.post(CRYPTO_API + method, json=params, timeout=20,
                      headers={"Crypto-Pay-API-Token": CRYPTO_TOKEN})
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Crypto Pay {method}: {data.get('error')}")
    return data["result"]


# xRocket (@xRocket → Pay API, новая версия «Current»). Если задан XROCKET_TOKEN — оплата идёт через xRocket.
XROCKET_TOKEN = os.environ.get("XROCKET_TOKEN", "").strip()
XROCKET_API = "https://pay.api.xrocket.exchange"


def xrocket_call(method, path, body=None, params=None):
    r = requests.request(method, XROCKET_API + path, json=body, params=params, timeout=20,
                         headers={"Authorization": "Bearer " + XROCKET_TOKEN, "Accept": "application/json"})
    if not 200 <= r.status_code < 300:
        try:
            pr = r.json()
            detail = pr.get("detail") or pr.get("title") or r.text
        except Exception:
            detail = r.text
        raise RuntimeError(f"xRocket {path}: HTTP {r.status_code} {str(detail)[:400]}")
    return r.json() if r.content else None


PROVIDER = "xrocket" if XROCKET_TOKEN else ("cryptobot" if CRYPTO_TOKEN else "")
WALLET = "@xRocket" if PROVIDER == "xrocket" else "@CryptoBot"


def crypto_create(code, user, title, usd, back_url):
    """Создаёт счёт. Возвращает (номер счёта, ссылка на оплату)."""
    if PROVIDER == "xrocket":
        body = {"priceAmount": str(usd), "numPayments": 1, "description": title,
                "clientInvoiceId": f"{code}-{user.id}-{int(time.time())}", "expiresIn": 3600 * 1000,
                "url": {"successUrl": back_url}}
        try:
            inv = xrocket_call("POST", "/api/v1/invoices", dict(body, priceCurrency="USD"))
        except RuntimeError as e:          # если счёт в долларах не принят — выставляем в USDT (1 USDT ≈ 1 $)
            logging.warning("xRocket: счёт в USD не создан (%s), пробую USDT", e)
            inv = xrocket_call("POST", "/api/v1/invoices", dict(body, priceCurrency="USDT"))
        links = inv.get("links") or {}
        url = links.get("telegramMiniAppLink") or links.get("telegramBotLink") or links.get("webLink")
        return "x" + str(inv["id"]), url
    inv = crypto_call(
        "createInvoice", currency_type="fiat", fiat="USD", amount=str(usd),
        accepted_assets=CRYPTO_ASSETS, description=title, payload=f"{code}:{user.id}",
        paid_btn_name="openBot", paid_btn_url=back_url,
        allow_comments=False, allow_anonymous=False, expires_in=3600)
    return str(inv["invoice_id"]), inv.get("mini_app_invoice_url") or inv.get("bot_invoice_url") or inv.get("pay_url")


def crypto_statuses(ids):
    """Возвращает {номер: (статус, сумма текстом)} — статусы active / paid / expired."""
    out = {}
    xr = [i for i in ids if i.startswith("x")]
    cb = [i for i in ids if not i.startswith("x")]
    for i in xr:
        if not XROCKET_TOKEN:
            continue
        inv = xrocket_call("GET", "/api/v1/invoice", params={"invoiceId": i[1:]})
        st = str(inv.get("status") or "").lower()
        if st not in ("paid", "active"):
            st = "expired" if st in ("expired", "cancelled", "canceled", "deleted") else "active"
        out[i] = (st, f"{inv.get('priceAmount')} {inv.get('priceCurrency', '')}".strip())
    if cb and CRYPTO_TOKEN:
        res = crypto_call("getInvoices", invoice_ids=",".join(cb[:100]))
        for inv in (res.get("items", res) if isinstance(res, dict) else res):
            out[str(inv["invoice_id"])] = (inv["status"], f"${inv.get('amount')} ({inv.get('paid_asset') or 'крипта'})")
    return out

# ----------------------------------------------------------------- память магазина
# Хранится в Telegram: файл shop.json, закреплённый в твоём чате с ботом оплаты.
# Там: файл парсера, кто оплатил и ещё не ввёл имя, и выданные ключи.
_store = {"file": None, "pending": {}, "keys": {}, "crypto": {}}
_store_lock = threading.Lock()
_store_loaded = False
_store_msg = None


def _load(oid):
    global _store_loaded, _store_msg
    if _store_loaded or not oid:
        return
    try:
        pm = bot.get_chat(oid).pinned_message
        if pm and pm.document and pm.document.file_name == "shop.json":
            raw = bot.download_file(bot.get_file(pm.document.file_id).file_path)
            _store.update(json.loads(raw.decode("utf-8")))
            _store.setdefault("crypto", {})
            _store_msg = pm.message_id
        _store_loaded = True
    except Exception as e:
        logging.warning("Магазин: не удалось загрузить shop.json (нажми /start в боте оплаты): %s", e)


def _save(oid):
    global _store_msg
    if not oid:
        return
    _load(oid)
    if not _store_loaded:   # не смогли прочитать старые данные — не затираем их, попробуем позже
        logging.warning("Магазин: shop.json не сохранён — сначала не удалось его прочитать")
        return
    data = json.dumps(_store, ensure_ascii=False).encode("utf-8")
    cap = "🗂 Данные магазина (не удаляй и не открепляй)"
    try:
        if _store_msg:
            bot.edit_message_media(types.InputMediaDocument(types.InputFile(io.BytesIO(data), file_name="shop.json"),
                                                            caption=cap), oid, _store_msg)
            return
    except Exception as e:
        if "not modified" in str(e):
            return
        logging.warning("Магазин: не удалось обновить shop.json: %s", e)
    try:
        msg = bot.send_document(oid, types.InputFile(io.BytesIO(data), file_name="shop.json"),
                                caption=cap, disable_notification=True)
        _store_msg = msg.message_id
        bot.pin_chat_message(oid, msg.message_id, disable_notification=True)
    except Exception as e:
        logging.warning("Магазин: не удалось сохранить shop.json: %s", e)


def setup(owner_id, courses_username):
    """Подключает все кнопки и команды. owner_id — функция, которая возвращает ID владельца."""
    if not bot:
        return

    def is_owner(uid):
        return uid == owner_id()

    def who(u):
        name = html.escape(" ".join(x for x in [u.first_name, u.last_name] if x) or "без имени")
        return name + (f" @{u.username}" if u.username else "")

    def tell_owner(text):
        oid = owner_id()
        if not oid:
            logging.warning("Магазин: не знаю владельца, уведомление не отправлено")
            return
        try:
            bot.send_message(oid, text)
        except Exception as e:
            logging.warning("Магазин: не могу написать владельцу (нажми /start в боте-магазине): %s", e)

    def menu():
        m = types.InlineKeyboardMarkup()
        for code, p in PRODUCTS.items():
            m.row(types.InlineKeyboardButton(p["btn"], callback_data="buy:" + code))
        return m

    def send_invoice(chat_id, code):
        p = PRODUCTS[code]
        bot.send_invoice(
            chat_id,
            title=p["title"],
            description=p["desc"].format(courses=courses_username),
            invoice_payload=code,
            provider_token="",          # для звёзд не нужен
            currency="XTR",             # XTR = Telegram Stars
            prices=[types.LabeledPrice(p["title"], p["price"])],
        )

    def choose(chat_id, code):
        """Спрашивает, как оплатить: криптой или звёздами."""
        p = PRODUCTS[code]
        if not PROVIDER:
            send_invoice(chat_id, code)
            return
        mk = types.InlineKeyboardMarkup()
        mk.row(types.InlineKeyboardButton(f"🪙 Криптой — ${p['usd']}", callback_data="cr:" + code))
        mk.row(types.InlineKeyboardButton(f"⭐ Звёздами — {p['price']} ⭐", callback_data="st:" + code))
        bot.send_message(chat_id, C.PAY_CHOOSE.format(title=html.escape(p["title"]), usd=p["usd"], stars=p["price"]),
                         reply_markup=mk)

    def crypto_invoice(chat_id, user, code):
        p = PRODUCTS[code]
        try:
            iid, url = crypto_create(code, user, p["title"], p["usd"], f"https://t.me/{bot.get_me().username}")
        except Exception as e:
            logging.warning("Магазин: не удалось создать крипто-счёт: %s", e)
            tell_owner(f"⚠️ <b>Не получилось создать крипто-счёт</b> ({WALLET})\n\n"
                       f"<code>{html.escape(str(e))[:1500]}</code>\n\nПерешли это сообщение в чат с Claude.")
            bot.send_message(chat_id, C.CRYPTO_OFF)
            send_invoice(chat_id, code)
            return
        with _store_lock:
            _load(owner_id())
            _store["crypto"][iid] = {"u": user.id, "c": chat_id, "p": code, "t": int(time.time()),
                                     "n": " ".join(x for x in [user.first_name, user.last_name] if x),
                                     "un": user.username or ""}
            _save(owner_id())
        mk = types.InlineKeyboardMarkup()
        mk.row(types.InlineKeyboardButton(f"💳 Оплатить ${p['usd']}", url=url))
        mk.row(types.InlineKeyboardButton("✅ Я оплатил — проверить", callback_data="chk:" + iid))
        mk.row(types.InlineKeyboardButton("🤔 Нет крипты — как купить", callback_data="cryptohelp"))
        bot.send_message(chat_id, C.CRYPTO_HOW.format(usd=p["usd"], what=p["what"], wallet=WALLET), reply_markup=mk)

    def check_crypto(only=None):
        """Проверяет крипто-счета. Возвращает статус счёта only (если задан)."""
        with _store_lock:
            _load(owner_id())
            ids = [only] if only else list(_store["crypto"].keys())
        ids = [i for i in ids if i]
        if not ids or not PROVIDER:
            return None
        status = None
        for iid, (st, amount_txt) in crypto_statuses(ids).items():
            if iid == only:
                status = st
            if st == "paid":
                with _store_lock:
                    info = _store["crypto"].pop(iid, None)   # кто первый забрал — тот и выдаёт
                    if info:
                        _save(owner_id())
                if info:
                    deliver(info["c"], info["u"], info["p"],
                            who_txt=html.escape(info.get("n") or "без имени") + (f" @{info['un']}" if info.get("un") else ""),
                            paid_txt=amount_txt, ref=f"Крипто-счёт №{iid} ({WALLET})")
            elif st == "expired":
                with _store_lock:
                    if _store["crypto"].pop(iid, None):
                        _save(owner_id())
        return status

    def crypto_loop():
        while True:
            time.sleep(8)
            try:
                if _store.get("crypto"):
                    check_crypto()
            except Exception as e:
                logging.warning("Магазин: проверка крипто-оплат: %s", e)

    def deliver(chat_id, uid, code, who_txt, paid_txt, ref, refund=""):
        """Выдаёт товар после любой оплаты и сообщает владельцу."""
        p = PRODUCTS.get(code, {"title": code})
        if code == "course":
            key = course_key_message(chat_id, uid, "✅ <b>Оплата прошла!</b>")
            extra = f"🔑 Ключ выдан автоматически: <code>{key}</code>"
        else:
            with _store_lock:
                _load(owner_id())
                _store["pending"][str(uid)] = ref
                _save(owner_id())
            send_parser(chat_id)
            bot.send_message(chat_id, C.SHOP_ASK_NAME)
            extra = "⏳ Жду от покупателя имя аккаунта — ключ выдам сам и пришлю тебе копию."
        tell_owner(f"💰 <b>Покупка!</b> {html.escape(p['title'])} — <b>{paid_txt}</b>\n"
                   f"👤 {who_txt}\n🆔 {uid}\n🧾 {html.escape(ref)}\n\n{extra}" + (f"\n\n{refund}" if refund else ""))

    def course_key_message(chat_id, uid, header):
        key = keys.make_key(uid)
        m = types.InlineKeyboardMarkup()
        m.row(types.InlineKeyboardButton("🚀 Открыть курсы", url=f"https://t.me/{courses_username}?start={key}"))
        bot.send_message(chat_id, C.SHOP_COURSE_KEY.format(header=header, key=key), reply_markup=m)
        return key

    def send_parser(chat_id):
        """Отправляет покупателю файл парсера и ссылку."""
        mk = None
        if C.PARSER_LINK:
            mk = types.InlineKeyboardMarkup()
            mk.row(types.InlineKeyboardButton("📥 Скачать MaisonCode", url=C.PARSER_LINK))
        bot.send_message(chat_id, C.SHOP_PARSER_PAID, reply_markup=mk, disable_web_page_preview=True)
        with _store_lock:
            _load(owner_id())
            fid = _store.get("file")
        if fid:
            try:
                bot.send_document(chat_id, fid, caption=C.SHOP_PARSER_FILE)
                return
            except Exception as e:
                logging.warning("Магазин: не удалось отправить файл парсера: %s", e)
        if not C.PARSER_LINK:
            tell_owner("⚠️ Покупатель оплатил парсер, а файла в боте нет. Пришли сюда .exe — бот запомнит его "
                       "и будет отправлять сам. Этому покупателю отправь вручную: ответь на сообщение с его 🆔.")

    def take_name(m):
        """Покупатель прислал имя аккаунта — выдаём ключ."""
        name = (m.text or "").strip().lstrip("@")
        if not re.fullmatch(mc_license.NAME_RE, name):
            bot.send_message(m.chat.id, C.SHOP_NAME_BAD)
            return
        u = m.from_user
        token = mc_license.issue(name, C.PARSER_PLAN)
        with _store_lock:
            charge = _store["pending"].pop(str(u.id), "")
            if token:
                _store["keys"].setdefault(str(u.id), []).append({"name": name, "key": token})
            else:
                _store["pending"][str(u.id)] = charge   # ждём, пока владелец выдаст ключ сам
            _save(owner_id())
        if token:
            bot.send_message(m.chat.id, C.SHOP_PARSER_KEY.format(name=html.escape(name), key=token))
            tell_owner(f"🔑 <b>Ключ парсера выдан автоматически</b>\n👤 {who(u)}\n🆔 {u.id}\n"
                       f"Имя аккаунта: <b>{html.escape(name)}</b>\n\n<code>{token}</code>")
        else:
            bot.send_message(m.chat.id, C.SHOP_NAME_MANUAL.format(name=html.escape(name)))
            tell_owner(f"🧾 <b>Нужен ключ парсера</b> (кейген в боте не подключён)\n👤 {who(u)}\n🆔 {u.id}\n"
                       f"Имя аккаунта: <b>{html.escape(name)}</b>\n\nСделай ключ в MaisonKeygen на это имя и "
                       "ответь на это сообщение ключом.")

    def waiting_name(uid):
        with _store_lock:
            _load(owner_id())
            return str(uid) in _store["pending"]

    # ------------------------------------------------------------- команды
    @bot.message_handler(commands=["start"])
    def start(m):
        arg = m.text.split(maxsplit=1)[1].strip() if len(m.text.split()) > 1 else ""
        if arg in PRODUCTS:          # пришёл по кнопке «Купить» — сразу к оплате
            choose(m.chat.id, arg)
            return
        bot.send_message(m.chat.id, C.SHOP_WELCOME, reply_markup=menu())

    @bot.message_handler(commands=["mykey"])
    def mykey(m):
        with _store_lock:
            _load(owner_id())
            got = _store["keys"].get(str(m.from_user.id), [])
        if not got:
            bot.send_message(m.chat.id, "У тебя пока нет ключей парсера. Купить — /start")
            return
        for k in got:
            bot.send_message(m.chat.id, C.SHOP_PARSER_KEY.format(name=html.escape(k["name"]), key=k["key"]))

    @bot.message_handler(commands=["getfile"])
    def getfile(m):
        uid = m.from_user.id
        with _store_lock:
            _load(owner_id())
            ok = is_owner(uid) or str(uid) in _store["keys"] or str(uid) in _store["pending"]
        if ok:
            send_parser(m.chat.id)
        else:
            bot.send_message(m.chat.id, "Файл доступен после покупки парсера — /start")

    @bot.message_handler(content_types=["document"],
                         func=lambda m: is_owner(m.from_user.id) and m.reply_to_message is None)
    def owner_file(m):
        with _store_lock:
            _load(owner_id())
            _store["file"] = m.document.file_id
            _save(owner_id())
        bot.send_message(m.chat.id, f"✅ Запомнил файл <b>{html.escape(m.document.file_name or 'файл')}</b> — "
                                    "теперь он сам уходит каждому, кто купил парсер.\n"
                                    "Новая версия? Просто пришли новый файл сюда.")

    @bot.message_handler(commands=["paysupport"])
    def paysupport(m):
        bot.send_message(m.chat.id, C.SHOP_SUPPORT)

    @bot.message_handler(commands=["terms"])
    def terms(m):
        bot.send_message(m.chat.id, C.SHOP_TERMS)

    @bot.message_handler(commands=["givekey"], func=lambda m: is_owner(m.from_user.id))
    def givekey(m):
        parts = m.text.split()
        uid = None
        if len(parts) > 1 and parts[1].isdigit():
            uid = int(parts[1])
        elif m.reply_to_message and m.reply_to_message.text:
            found = ID_RE.search(m.reply_to_message.text)
            uid = int(found.group(1)) if found else None
        if not uid:
            bot.send_message(m.chat.id, "Напиши так: <code>/givekey 123456789</code> (ID человека) "
                                        "или ответь этой командой на сообщение с 🆔")
            return
        key = keys.make_key(uid)
        link = f"https://t.me/{courses_username}?start={key}"
        try:
            course_key_message(uid, uid, "🎁 <b>Тебе подарили доступ к курсам!</b>")
            sent = "✅ Ключ отправлен человеку."
        except Exception:
            sent = "⚠️ Человеку отправить не получилось (он не нажимал /start в этом боте) — перешли ему сам."
        bot.send_message(m.chat.id, f"🔑 Ключ для 🆔 {uid}:\n<code>{key}</code>\n\nСсылка: {link}\n\n{sent}",
                         disable_web_page_preview=True)

    @bot.message_handler(commands=["refund"], func=lambda m: is_owner(m.from_user.id))
    def refund(m):
        parts = m.text.split()
        if len(parts) < 3 or not parts[1].isdigit():
            bot.send_message(m.chat.id, "Напиши так: <code>/refund ID ЧЕК</code> — оба есть в уведомлении о покупке")
            return
        try:
            bot.refund_star_payment(int(parts[1]), parts[2])
            bot.send_message(m.chat.id, "✅ Звёзды возвращены.")
        except Exception as e:
            bot.send_message(m.chat.id, f"❌ Не получилось: {html.escape(str(e))}")

    # ------------------------------------------------------------- оплата
    @bot.callback_query_handler(func=lambda c: c.data.split(":", 1)[0] in ("buy", "st", "cr"))
    def on_buy(c):
        kind, code = c.data.split(":", 1)
        bot.answer_callback_query(c.id)
        if code not in PRODUCTS:
            return
        if kind == "buy":
            choose(c.message.chat.id, code)
        elif kind == "st":
            send_invoice(c.message.chat.id, code)
        else:
            crypto_invoice(c.message.chat.id, c.from_user, code)

    @bot.callback_query_handler(func=lambda c: c.data.startswith("chk:"))
    def on_check(c):
        iid = c.data.split(":", 1)[1]
        with _store_lock:
            waiting = iid in _store.get("crypto", {})
        if not waiting:
            bot.answer_callback_query(c.id, "✅ Этот счёт уже обработан — посмотри сообщения выше")
            return
        try:
            st = check_crypto(iid)
        except Exception as e:
            logging.warning("Магазин: проверка счёта: %s", e)
            st = None
        if st == "paid":
            bot.answer_callback_query(c.id, "✅ Оплата получена!")
        elif st == "expired":
            bot.answer_callback_query(c.id)
            bot.send_message(c.message.chat.id, C.CRYPTO_EXPIRED)
        else:
            bot.answer_callback_query(c.id, C.CRYPTO_NOT_YET, show_alert=True)

    @bot.callback_query_handler(func=lambda c: c.data == "cryptohelp")
    def on_cryptohelp(c):
        bot.answer_callback_query(c.id)
        bot.send_message(c.message.chat.id, C.CRYPTO_BUY_HELP.format(wallet=WALLET))

    @bot.pre_checkout_query_handler(func=lambda q: True)
    def pre_checkout(q):
        ok = q.invoice_payload in PRODUCTS
        bot.answer_pre_checkout_query(q.id, ok=ok, error_message=None if ok else "Товар не найден, попробуй ещё раз")

    @bot.message_handler(content_types=["successful_payment"])
    def paid(m):
        pay = m.successful_payment
        u = m.from_user
        ch = pay.telegram_payment_charge_id
        deliver(m.chat.id, u.id, pay.invoice_payload, who_txt=who(u), paid_txt=f"{pay.total_amount} ⭐",
                ref=f"Звёзды, чек {ch}", refund=f"Вернуть звёзды: <code>/refund {u.id} {ch}</code>")

    # ------------------------------------------------------------- переписка
    @bot.message_handler(func=lambda m: is_owner(m.from_user.id) and m.reply_to_message is not None,
                         content_types=["text", "photo", "document", "video", "voice"])
    def owner_reply(m):
        src = m.reply_to_message.text or m.reply_to_message.caption or ""
        found = ID_RE.search(src)
        if not found:
            bot.send_message(m.chat.id, "Не вижу 🆔 в сообщении, на которое ты ответил.")
            return
        uid = int(found.group(1))
        try:
            bot.send_message(uid, "📩 <b>Ответ от MaisonCode:</b>")
            bot.copy_message(uid, m.chat.id, m.message_id)
            bot.send_message(m.chat.id, "✅ Отправлено")
        except Exception as e:
            bot.send_message(m.chat.id, f"❌ Не дошло: {html.escape(str(e))}")

    @bot.message_handler(func=lambda m: m.text and not m.text.startswith("/") and waiting_name(m.from_user.id))
    def name_reply(m):
        take_name(m)

    @bot.message_handler(func=lambda m: not is_owner(m.from_user.id),
                         content_types=["text", "photo", "document"])
    def from_buyer(m):
        oid = owner_id()
        if not oid:
            bot.send_message(m.chat.id, C.SHOP_WELCOME, reply_markup=menu())
            return
        body = f"\n\n💬 <code>{html.escape(m.text)}</code>" if m.text else "\n\n📎 Файл — ниже"
        tell_owner(f"📨 <b>Сообщение от покупателя</b>\n👤 {who(m.from_user)}\n🆔 {m.from_user.id}{body}\n\n"
                   "↩️ Ответь на ЭТО сообщение — ответ уйдёт человеку.")
        if not m.text:
            try:
                bot.forward_message(oid, m.chat.id, m.message_id)
            except Exception:
                pass
        bot.send_message(m.chat.id, C.SHOP_GOT_MESSAGE)

    mc_license.signer()   # проверяем кейген сразу при запуске
    if PROVIDER:
        threading.Thread(target=crypto_loop, daemon=True).start()
        logging.info("Оплата криптой (%s) включена", WALLET)
    else:
        logging.info("XROCKET_TOKEN / CRYPTO_PAY_TOKEN не заданы — оплата только звёздами")
    try:
        bot.set_my_commands([
            types.BotCommand("start", "Купить"),
            types.BotCommand("mykey", "Мои ключи парсера"),
            types.BotCommand("getfile", "Скачать парсер"),
            types.BotCommand("paysupport", "Помощь с оплатой"),
            types.BotCommand("terms", "Условия"),
        ])
    except Exception as e:
        logging.warning("Магазин: не удалось поставить команды: %s", e)
