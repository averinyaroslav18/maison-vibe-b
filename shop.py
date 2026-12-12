# -*- coding: utf-8 -*-
"""
MAISON SHOP — бот для оплаты звёздами (Telegram Stars).

Работает на том же сервере Render, что и курс-бот (запускается из bot.py),
поэтому второй сервер не нужен. Включается, когда в Render есть переменная SHOP_TOKEN.

Что продаём (цены — в content.py):
  🎓 Доступ к MAISON VIBE навсегда — после оплаты бот сразу выдаёт ключ.
  🔎 Парсер MaisonCode навсегда — после оплаты покупатель присылает код устройства,
     он приходит тебе, ты делаешь ключ в своём кейгене и отвечаешь на сообщение.

Команды владельца в этом боте:
  /givekey 123456789         — бесплатный ключ к курсу для человека с этим ID
  /refund 123456789 ЧЕК      — вернуть звёзды (ЧЕК есть в уведомлении о покупке)
  Ответ (свайп влево) на сообщение с 🆔 — уходит этому человеку.
"""
import os
import re
import html
import logging
import urllib.parse

import telebot
from telebot import types

import content as C
import keys

TOKEN = os.environ.get("SHOP_TOKEN", "").strip()
bot = telebot.TeleBot(TOKEN, parse_mode="HTML") if TOKEN else None

PRODUCTS = {
    "course": {
        "title": "MAISON VIBE — доступ навсегда",
        "desc": "Курс с нуля, промты против ИИ-слопа, топ-20 инструментов и всё остальное в @{courses}. Навсегда.",
        "price": C.COURSE_PRICE,
        "btn": f"🎓 Доступ к курсам — {C.COURSE_PRICE} ⭐",
    },
    "parser": {
        "title": "Парсер MaisonCode — навсегда",
        "desc": "Программа для поиска клиентов. Ключ привязывается к твоему компьютеру. Навсегда.",
        "price": C.PARSER_PRICE,
        "btn": f"🔎 Парсер MaisonCode — {C.PARSER_PRICE} ⭐",
    },
}

ID_RE = re.compile(r"🆔\s*(\d+)")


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

    def course_key_message(chat_id, uid, header):
        key = keys.make_key(uid)
        m = types.InlineKeyboardMarkup()
        m.row(types.InlineKeyboardButton("🚀 Открыть курсы", url=f"https://t.me/{courses_username}?start={key}"))
        bot.send_message(chat_id, C.SHOP_COURSE_KEY.format(header=header, key=key), reply_markup=m)
        return key

    # ------------------------------------------------------------- команды
    @bot.message_handler(commands=["start"])
    def start(m):
        arg = m.text.split(maxsplit=1)[1].strip() if len(m.text.split()) > 1 else ""
        bot.send_message(m.chat.id, C.SHOP_WELCOME, reply_markup=menu())
        if arg in PRODUCTS:
            send_invoice(m.chat.id, arg)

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
    @bot.callback_query_handler(func=lambda c: c.data.startswith("buy:"))
    def on_buy(c):
        code = c.data.split(":", 1)[1]
        bot.answer_callback_query(c.id)
        if code in PRODUCTS:
            send_invoice(c.message.chat.id, code)

    @bot.pre_checkout_query_handler(func=lambda q: True)
    def pre_checkout(q):
        ok = q.invoice_payload in PRODUCTS
        bot.answer_pre_checkout_query(q.id, ok=ok, error_message=None if ok else "Товар не найден, попробуй ещё раз")

    @bot.message_handler(content_types=["successful_payment"])
    def paid(m):
        pay = m.successful_payment
        u = m.from_user
        code = pay.invoice_payload
        p = PRODUCTS.get(code, {"title": code})
        if code == "course":
            key = course_key_message(m.chat.id, u.id, "✅ <b>Оплата прошла!</b>")
            extra = f"🔑 Ключ выдан автоматически: <code>{key}</code>"
        else:
            check = pay.telegram_payment_charge_id[-8:]
            dm = urllib.parse.quote(C.SHOP_PARSER_DM.format(check=check))
            mk = types.InlineKeyboardMarkup()
            mk.row(types.InlineKeyboardButton("✉️ Написать владельцу",
                                              url=f"https://t.me/{C.AUTHOR_TG.lstrip('@')}?text={dm}"))
            bot.send_message(m.chat.id, C.SHOP_PARSER_PAID, reply_markup=mk)
            extra = (f"⏳ Покупатель напишет тебе в личку ({C.AUTHOR_TG}) с чеком <code>{check}</code> — "
                     "сверь его с этим уведомлением и выдай ключ.")
        tell_owner(
            f"💰 <b>Покупка!</b> {html.escape(p['title'])} — <b>{pay.total_amount} ⭐</b>\n"
            f"👤 {who(u)}\n🆔 {u.id}\n🧾 Чек: <code>{pay.telegram_payment_charge_id}</code>\n\n{extra}\n\n"
            f"Вернуть звёзды: <code>/refund {u.id} {pay.telegram_payment_charge_id}</code>"
        )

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

    try:
        bot.set_my_commands([
            types.BotCommand("start", "Купить"),
            types.BotCommand("paysupport", "Помощь с оплатой"),
            types.BotCommand("terms", "Условия"),
        ])
    except Exception as e:
        logging.warning("Магазин: не удалось поставить команды: %s", e)
