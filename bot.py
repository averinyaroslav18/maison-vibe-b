# -*- coding: utf-8 -*-
"""
MAISON VIBE — Telegram-бот про вайбкодинг.
Тексты лежат в content.py. Этот файл — только «механика».

Запуск:
  • На Render — сам включит режим вебхука (переменная RENDER_EXTERNAL_URL есть автоматически).
  • На компьютере — просто `python bot.py` (режим опроса).
Токен берётся из переменной окружения BOT_TOKEN.
"""
import os
import html
import random
import logging

import telebot
from telebot import types

import content as C

logging.basicConfig(level=logging.INFO)
TOKEN = os.environ.get("BOT_TOKEN", "").strip()
if not TOKEN:
    raise SystemExit("Нет BOT_TOKEN. Добавь токен от @BotFather в переменные окружения.")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

# ----------------------------------------------------------------- подписка на канал
# Бот должен быть АДМИНОМ канала, иначе Telegram не даст проверить подписку.
CHANNEL_ID = os.environ.get("CHANNEL_ID", "@maisoncode999").strip()
_sub_cache = {}  # user_id -> время, до которого считаем подписанным
SUB_CACHE_SEC = 600


def is_subscribed(user_id):
    import time
    if not CHANNEL_ID:
        return True
    now = time.time()
    if _sub_cache.get(user_id, 0) > now:
        return True
    try:
        member = bot.get_chat_member(CHANNEL_ID, user_id)
        ok = member.status in ("member", "administrator", "creator", "restricted")
    except Exception as e:
        # Бот не админ в канале или канал не найден — не блокируем людей, просто пишем в лог
        logging.warning("Не могу проверить подписку (сделай бота админом канала): %s", e)
        return True
    if ok:
        _sub_cache[user_id] = now + SUB_CACHE_SEC
    return ok


def gate_markup():
    return kb([[("📢 Подписаться на канал", C.CHANNEL)], [("✅ Я подписался", "checksub")]])


def send_gate(chat_id):
    bot.send_message(chat_id, C.SUB_GATE, reply_markup=gate_markup())


# ----------------------------------------------------------------- кнопки
def kb(rows):
    """rows = [[(текст, callback_or_url), ...], ...]"""
    m = types.InlineKeyboardMarkup()
    for row in rows:
        btns = []
        for text, data in row:
            if data.startswith("http"):
                btns.append(types.InlineKeyboardButton(text, url=data))
            else:
                btns.append(types.InlineKeyboardButton(text, callback_data=data))
        m.row(*btns)
    return m


BACK = [("⬅️ В меню", "menu")]


def main_menu():
    return kb([
        [("🎓 Курс с нуля", "course"), ("❓ Вопросы", "faq")],
        [("🎨 Промты против слопа", "prompts"), ("🛠 Топ-20", "tools")],
        [("💸 Бесплатные замены", "swaps"), ("💰 Клиенты", "clients")],
        [("🧯 Скорая помощь", "rescue"), ("📖 Словарь", "glossary")],
        [("🎯 Челлендж 7 дней", "challenge"), ("🎲 Совет", "tip")],
        [("🎬 Из моего TikTok", "tiktok")],
        [("📢 Канал", C.CHANNEL), ("✉️ Автор", "https://t.me/" + C.AUTHOR_TG.lstrip("@"))],
    ])


# ----------------------------------------------------------------- экраны
def screen(data):
    """Возвращает (текст, клавиатура) для callback_data."""
    if data == "menu":
        return C.WELCOME, main_menu()

    # --- курс
    if data == "course":
        rows = [[(f"{i + 1}. {l['title']}", f"les:{i}")] for i, l in enumerate(C.LESSONS)]
        return "🎓 <b>Курс «Вайбкодинг с нуля»</b>\n\n10 коротких уроков. Иди по порядку — после каждого есть задание.", kb(rows + [BACK])
    if data.startswith("les:"):
        i = int(data.split(":")[1])
        l = C.LESSONS[i]
        text = (f"🎓 <b>Урок {i + 1}/{len(C.LESSONS)}. {l['title']}</b>\n\n{l['text']}\n\n"
                f"📝 <b>Задание:</b> {l['task']}")
        nav = []
        if i > 0:
            nav.append(("◀️ Назад", f"les:{i - 1}"))
        if i < len(C.LESSONS) - 1:
            nav.append(("Дальше ▶️", f"les:{i + 1}"))
        return text, kb([nav, [("📚 Все уроки", "course")], BACK])

    # --- вопросы
    if data == "faq":
        rows = [[(c["cat"], f"fc:{i}")] for i, c in enumerate(C.FAQ)]
        return "❓ <b>Вопросы и ответы</b>\n\nВыбери тему — или просто напиши свой вопрос сообщением.", kb(rows + [BACK])
    if data.startswith("fc:"):
        ci = int(data.split(":")[1])
        cat = C.FAQ[ci]
        rows = [[(it["q"], f"fq:{ci}:{qi}")] for qi, it in enumerate(cat["items"])]
        return f"<b>{cat['cat']}</b>", kb(rows + [[("⬅️ Темы", "faq")], BACK])
    if data.startswith("fq:"):
        _, ci, qi = data.split(":")
        it = C.FAQ[int(ci)]["items"][int(qi)]
        return f"❓ <b>{it['q']}</b>\n\n{it['a']}", kb([[("⬅️ К вопросам", f"fc:{ci}")], BACK])

    # --- промты
    if data == "prompts":
        rows = [[(p["title"], f"pr:{i}")] for i, p in enumerate(C.PROMPTS)]
        return ("🎨 <b>Промты против ИИ-слопа</b>\n\nЧтобы сайт выглядел как от студии, а не «сделано нейросетью». "
                "Нажми на промт — текст копируется по тапу."), kb(rows + [BACK])
    if data.startswith("pr:"):
        i = int(data.split(":")[1])
        p = C.PROMPTS[i]
        nav = []
        if i > 0:
            nav.append(("◀️", f"pr:{i - 1}"))
        if i < len(C.PROMPTS) - 1:
            nav.append(("▶️", f"pr:{i + 1}"))
        text = f"<b>{p['title']}</b>\n\n<pre>{html.escape(p['text'])}</pre>\n👆 Тапни по тексту, чтобы скопировать"
        return text, kb([nav, [("📋 Все промты", "prompts")], BACK])

    # --- инструменты
    if data == "tools":
        rows = [[(c["cat"], f"tc:{i}")] for i, c in enumerate(C.TOOLS)]
        return "🛠 <b>Топ-20 инструментов для Claude</b>\n\n" + C.TOOLS_START, kb(rows + [BACK])
    if data.startswith("tc:"):
        i = int(data.split(":")[1])
        c = C.TOOLS[i]
        n0 = i * 4
        lines = [f"<b>{n0 + k + 1:02d}. <a href=\"{url}\">{name}</a></b> — {desc}"
                 for k, (name, desc, url) in enumerate(c["items"])]
        text = f"<b>{c['cat']}</b>\n<i>{c['about']}</i>\n\n" + "\n\n".join(lines)
        nav = []
        if i > 0:
            nav.append(("◀️", f"tc:{i - 1}"))
        if i < len(C.TOOLS) - 1:
            nav.append(("▶️", f"tc:{i + 1}"))
        return text, kb([nav, [("🛠 Все категории", "tools")], BACK])

    # --- простые страницы
    if data == "swaps":
        return C.FREE_SWAPS, kb([BACK])
    if data == "clients":
        return C.CLIENTS, kb([[("✉️ Написать автору", "https://t.me/" + C.AUTHOR_TG.lstrip("@"))], BACK])
    if data == "challenge":
        return C.CHALLENGE, kb([[("📢 Канал", C.CHANNEL)], [("🎓 Начать с урока 1", "les:0")], BACK])
    if data == "tiktok":
        return C.TIKTOK_IDEAS, kb([[("🎵 TikTok", C.TIKTOK), ("📢 Канал", C.CHANNEL)], BACK])
    if data == "tip":
        return "🎲 <b>Совет вайбкодеру</b>\n\n" + random.choice(C.TIPS), kb([[("🎲 Ещё совет", "tip")], BACK])
    if data == "glossary":
        text = "📖 <b>Словарь вайбкодера</b>\n\n" + "\n".join(f"<b>{w}</b> — {d}" for w, d in C.GLOSSARY)
        return text, kb([BACK])
    if data == "rescue":
        rows = [[(t, f"rs:{i}")] for i, (t, _) in enumerate(C.RESCUE)]
        return "🧯 <b>Скорая помощь</b>\n\nГотовые фразы для ИИ, когда что-то сломалось. Выбери ситуацию:", kb(rows + [BACK])
    if data.startswith("rs:"):
        i = int(data.split(":")[1])
        t, p = C.RESCUE[i]
        return (f"🧯 <b>{t}</b>\n\n<pre>{html.escape(p)}</pre>\n👆 Тапни, чтобы скопировать. Замени [скобки] на своё."), \
            kb([[("⬅️ Ситуации", "rescue")], BACK])

    return C.WELCOME, main_menu()


# ----------------------------------------------------------------- поиск
def search(query):
    q = query.lower().replace("ё", "е")
    scored = []
    for ci, cat in enumerate(C.FAQ):
        for qi, it in enumerate(cat["items"]):
            score = 0
            for key in it["keys"]:
                if key.replace("ё", "е") in q:
                    score += 2 + len(key.split())
            for word in it["q"].lower().replace("ё", "е").split():
                w = word.strip("?.,!«»")
                if len(w) > 4 and w[:5] in q:
                    score += 1
            if score:
                scored.append((score, ci, qi))
    scored.sort(reverse=True)
    return scored[:3]


# ----------------------------------------------------------------- хендлеры
def send_screen(chat_id, user_id, key):
    if not is_subscribed(user_id):
        send_gate(chat_id)
        return
    text, markup = screen(key)
    bot.send_message(chat_id, text, reply_markup=markup, disable_web_page_preview=True)


@bot.message_handler(commands=["start", "menu", "help"])
def cmd_start(m):
    send_screen(m.chat.id, m.from_user.id, "menu")


@bot.message_handler(commands=["course"])
def cmd_course(m):
    send_screen(m.chat.id, m.from_user.id, "course")


@bot.message_handler(commands=["tools"])
def cmd_tools(m):
    send_screen(m.chat.id, m.from_user.id, "tools")


@bot.message_handler(commands=["prompts"])
def cmd_prompts(m):
    send_screen(m.chat.id, m.from_user.id, "prompts")


@bot.callback_query_handler(func=lambda c: True)
def on_button(c):
    chat_id, msg_id = c.message.chat.id, c.message.message_id
    if not is_subscribed(c.from_user.id):
        try:
            bot.answer_callback_query(c.id, C.SUB_NOT_YET, show_alert=(c.data == "checksub"))
        except Exception:
            pass
        if c.data != "checksub":
            send_gate(chat_id)
        return
    data = "menu" if c.data == "checksub" else c.data
    try:
        text, markup = screen(data)
        bot.edit_message_text(text, chat_id, msg_id, reply_markup=markup, disable_web_page_preview=True)
    except telebot.apihelper.ApiTelegramException as e:
        if "message is not modified" not in str(e):
            # старое сообщение нельзя изменить — шлём новое
            text, markup = screen(data)
            bot.send_message(chat_id, text, reply_markup=markup, disable_web_page_preview=True)
    finally:
        try:
            bot.answer_callback_query(c.id, "Доступ открыт 🔓" if c.data == "checksub" else None)
        except Exception:
            pass


@bot.message_handler(content_types=["text"])
def on_text(m):
    if not is_subscribed(m.from_user.id):
        send_gate(m.chat.id)
        return
    found = search(m.text or "")
    if not found:
        bot.send_message(m.chat.id, C.NOT_FOUND, reply_markup=kb([BACK]))
        return
    _, ci, qi = found[0]
    best = C.FAQ[ci]["items"][qi]
    text = f"❓ <b>{best['q']}</b>\n\n{best['a']}"
    rows = [[("Ещё: " + C.FAQ[c]["items"][q]["q"], f"fq:{c}:{q}")] for _, c, q in found[1:]]
    bot.send_message(m.chat.id, text, reply_markup=kb(rows + [BACK]), disable_web_page_preview=True)


def set_commands():
    try:
        bot.set_my_commands([
            types.BotCommand("start", "Главное меню"),
            types.BotCommand("course", "Курс с нуля"),
            types.BotCommand("prompts", "Промты против ИИ-слопа"),
            types.BotCommand("tools", "Топ-20 инструментов"),
        ])
    except Exception as e:
        logging.warning("Не удалось поставить команды: %s", e)


# ----------------------------------------------------------------- запуск
if __name__ == "__main__":
    set_commands()
    public_url = os.environ.get("RENDER_EXTERNAL_URL")
    if public_url:
        # Режим сервера (Render): Telegram сам присылает сообщения на наш адрес
        from flask import Flask, request

        app = Flask(__name__)
        path = "/hook/" + TOKEN.split(":")[0]

        @app.route("/", methods=["GET"])
        def alive():
            return "MAISON VIBE bot is running"

        @app.route(path, methods=["POST"])
        def hook():
            update = telebot.types.Update.de_json(request.get_data().decode("utf-8"))
            bot.process_new_updates([update])
            return "ok"

        bot.remove_webhook()
        bot.set_webhook(url=public_url.rstrip("/") + path)
        logging.info("Webhook set")
        app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
    else:
        # Режим компьютера: бот сам спрашивает Telegram о новых сообщениях
        bot.remove_webhook()
        logging.info("Бот запущен. Не закрывай это окно.")
        bot.infinity_polling(skip_pending=True)
