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
import keys
import shop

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


SHOP_USERNAME = os.environ.get("SHOP_BOT", "").strip().lstrip("@")  # заполнится сам при запуске
FREE_SCREENS = ("menu", "lock", "enterkey")


def buy_url():
    if SHOP_USERNAME:
        return f"https://t.me/{SHOP_USERNAME}?start=course"
    return "https://t.me/" + C.PAY_BOT.lstrip("@") + "?start=course"


def main_menu(locked=False):
    rows = [
        [("🎓 Курс с нуля", "course"), ("❓ Вопросы", "faq")],
        [("🔥 Практика: проекты", "practice"), ("💎 Фишки", "hacks")],
        [("🔎 Парсер и продажи", "parser")],
        [("🧰 Каталог инструментов", "box"), ("🛠 Топ-20", "tools")],
        [("🎨 Промты против слопа", "prompts")],
        [("💸 Бесплатные замены", "swaps"), ("💰 Клиенты", "clients")],
        [("🧯 Скорая помощь", "rescue"), ("📖 Словарь", "glossary")],
        [("🎯 Челлендж 7 дней", "challenge"), ("🎲 Совет", "tip")],
        [("🎬 Из моего TikTok", "tiktok")],
    ]
    if locked:
        rows = [[("🔒 " + t, d) for t, d in row] for row in rows]
        rows = [[(f"💎 Купить ключ — {C.COURSE_PRICE} ⭐", buy_url())], [("🔑 Ввести ключ", "enterkey")]] + rows
    rows.append([("📢 Канал", C.CHANNEL), ("✉️ Автор", "https://t.me/" + C.AUTHOR_TG.lstrip("@"))])
    return kb(rows)


def lock_markup():
    return kb([[(f"💎 Купить ключ — {C.COURSE_PRICE} ⭐", buy_url())], [("🔑 У меня есть ключ", "enterkey")], BACK])


def toolbox_pages(cat, limit=3300):
    """Делит инструменты категории на страницы, чтобы влезть в лимит Telegram."""
    entries = [f"🔹 <b><a href=\"{url}\">{html.escape(name)}</a></b> — {html.escape(what)}\n💡 {html.escape(how)}"
               for name, what, how, url in cat["items"]]
    pages, cur, size = [], [], 0
    for e in entries:
        if cur and size + len(e) > limit:
            pages.append(cur)
            cur, size = [], 0
        cur.append(e)
        size += len(e) + 2
    if cur:
        pages.append(cur)
    return pages


# ----------------------------------------------------------------- экраны
def screen(data, locked=False):
    """Возвращает (текст, клавиатура) для callback_data."""
    if data == "menu":
        if locked:
            return C.WELCOME + C.LOCK_NOTE, main_menu(True)
        return C.WELCOME, main_menu()
    if data == "lock":
        return C.LOCKED, lock_markup()
    if data == "enterkey":
        return C.ENTER_KEY, kb([[(f"💎 Купить ключ — {C.COURSE_PRICE} ⭐", buy_url())], BACK])

    # --- курс
    if data == "course":
        lines, rows, n = [C.COURSE_INTRO, ""], [], 0
        for mod in C.COURSE:
            lines.append(f"<b>{mod['module']}</b>")
            for l in mod["lessons"]:
                lines.append(f"   {n + 1}. {l['title']} · {len(l['cards'])} карт.")
                rows.append([(f"{n + 1}. {l['title']}", f"lc:{n}:0")])
                n += 1
            lines.append("")
        return "\n".join(lines).strip(), kb(rows + [[(f"💳 Оплатить в {C.PAY_BOT}", buy_url())], BACK])
    if data.startswith("les:"):
        data = "lc:" + data.split(":")[1] + ":0"
    if data.startswith("lc:"):
        _, i, j = data.split(":")
        i, j = int(i), int(j)
        mod, l = C.COURSE_FLAT[i]
        cards = l["cards"]
        j = max(0, min(j, len(cards) - 1))
        bar = "▰" * (j + 1) + "▱" * (len(cards) - j - 1)
        text = (f"<i>{mod} · урок {i + 1}/{len(C.COURSE_FLAT)}</i>\n"
                f"🎓 <b>{l['title']}</b>\n{bar}  {j + 1}/{len(cards)}\n\n{cards[j]}")
        nav = []
        if j > 0:
            nav.append(("◀️", f"lc:{i}:{j - 1}"))
        if j < len(cards) - 1:
            nav.append(("Дальше ▶️", f"lc:{i}:{j + 1}"))
        else:
            nav.append(("📝 Задание и квиз ▶️", f"lq:{i}"))
        return text, kb([nav, [("📚 Все уроки", "course")], BACK])
    if data.startswith("lq:"):
        i = int(data.split(":")[1])
        _, l = C.COURSE_FLAT[i]
        q, opts, _, _ = l["quiz"]
        text = (f"🎓 <b>{l['title']}</b>\n\n📝 <b>Задание:</b>\n{l['task']}\n\n"
                f"🧩 <b>Проверь себя:</b>\n{q}")
        rows = [[(o, f"la:{i}:{k}")] for k, o in enumerate(opts)]
        return text, kb(rows + [[("◀️ К карточкам", f"lc:{i}:{len(l['cards']) - 1}")], BACK])
    if data.startswith("la:"):
        _, i, k = data.split(":")
        i, k = int(i), int(k)
        _, l = C.COURSE_FLAT[i]
        q, opts, right, why = l["quiz"]
        if k == right:
            text = f"✅ <b>Верно!</b>\n\n{why}"
            if i < len(C.COURSE_FLAT) - 1:
                text += f"\n\n➡️ Дальше: <b>{C.COURSE_FLAT[i + 1][1]['title']}</b>"
                rows = [[("Следующий урок ▶️", f"lc:{i + 1}:0")]]
            else:
                text += "\n\n🎉 <b>Курс пройден!</b> Переходи в 🔥 Практику — там 5 проектов по шагам."
                rows = [[("🔥 Практика", "practice")]]
        else:
            text = f"❌ <b>Не совсем.</b> Ты выбрал: «{opts[k]}»\n\nПодумай ещё раз 🙂"
            rows = [[("🔁 Попробовать ещё", f"lq:{i}")], [("◀️ Перечитать урок", f"lc:{i}:0")]]
        return text, kb(rows + [[("📚 Все уроки", "course")], BACK])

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

    # --- практика: проекты по шагам
    if data == "practice":
        rows = [[(p["title"], f"pj:{i}")] for i, p in enumerate(C.PROJECTS)]
        return C.PRACTICE_INTRO, kb(rows + [BACK])
    if data.startswith("pj:"):
        i = int(data.split(":")[1])
        p = C.PROJECTS[i]
        text = f"🔥 <b>{p['title']}</b>\n\n{p['about']}\n\n<b>Шаги:</b>\n" + "\n".join(
            f"{j + 1}) {s['title']}" for j, s in enumerate(p["steps"]))
        rows = [[(f"{j + 1}) {s['title']}", f"ps:{i}:{j}")] for j, s in enumerate(p["steps"])]
        return text, kb(rows + [[("🔥 Все проекты", "practice")], BACK])
    if data.startswith("ps:"):
        _, i, j = data.split(":")
        i, j = int(i), int(j)
        p = C.PROJECTS[i]
        s = p["steps"][j]
        parts = [f"🔥 <b>{p['title']}</b>\nШаг {j + 1}/{len(p['steps'])}: <b>{s['title']}</b>\n\n{s['text']}"]
        for label, t in s["templates"]:
            parts.append(f"<b>{label}</b>\n<pre>{html.escape(t)}</pre>")
        if s["templates"]:
            parts.append("👆 Тапни по тексту, чтобы скопировать. Замени [скобки] на своё.")
        nav = []
        if j > 0:
            nav.append(("◀️ Назад", f"ps:{i}:{j - 1}"))
        if j < len(p["steps"]) - 1:
            nav.append(("Дальше ▶️", f"ps:{i}:{j + 1}"))
        elif i < len(C.PROJECTS) - 1:
            nav.append(("Следующий проект ⏭", f"pj:{i + 1}"))
        return "\n\n".join(parts), kb([nav, [("📋 Шаги проекта", f"pj:{i}"), ("🔥 Проекты", "practice")], BACK])

    # --- фишки
    if data == "hacks":
        rows = [[(t, f"hk:{i}")] for i, (t, _, _) in enumerate(C.HACKS)]
        return C.HACKS_INTRO, kb(rows + [BACK])
    if data.startswith("hk:"):
        i = int(data.split(":")[1])
        t, body, prompt = C.HACKS[i]
        text = f"💎 <b>{t}</b>\n\n{body}"
        if prompt:
            text += f"\n\n<b>Промт:</b>\n<pre>{html.escape(prompt)}</pre>\n👆 Тапни, чтобы скопировать."
        nav = []
        if i > 0:
            nav.append(("◀️", f"hk:{i - 1}"))
        if i < len(C.HACKS) - 1:
            nav.append(("▶️", f"hk:{i + 1}"))
        return text, kb([nav, [("💎 Все фишки", "hacks")], BACK])

    # --- парсер и продажи
    if data == "parser":
        rows = [[(p["title"], f"pg:{i}")] for i, p in enumerate(C.PARSER_GUIDE)]
        return C.PARSER_INTRO, kb(rows + [[("💳 Купить парсер — @MaisonPaymentBot", buy_url())], BACK])
    if data.startswith("pg:"):
        i = int(data.split(":")[1])
        p = C.PARSER_GUIDE[i]
        parts = [f"<b>{p['title']}</b>\n\n{p['text']}"]
        for label, t in p["templates"]:
            parts.append(f"<b>{label}</b>\n<pre>{html.escape(t)}</pre>")
        if p["templates"]:
            parts.append("👆 Тапни по тексту, чтобы скопировать. Замени [скобки] на своё.")
        nav = []
        if i > 0:
            nav.append(("◀️", f"pg:{i - 1}"))
        if i < len(C.PARSER_GUIDE) - 1:
            nav.append(("▶️", f"pg:{i + 1}"))
        return "\n\n".join(parts), kb([nav, [("🔎 Все темы", "parser")], BACK])

    # --- каталог инструментов
    if data == "box":
        rows = [[(f"{c['cat']} · {len(c['items'])}", f"bx:{i}:0")] for i, c in enumerate(C.TOOLBOX)]
        return C.TOOLBOX_INTRO, kb(rows + [BACK])
    if data.startswith("bx:"):
        _, i, pg = data.split(":")
        i, pg = int(i), int(pg)
        c = C.TOOLBOX[i]
        pages = toolbox_pages(c)
        pg = max(0, min(pg, len(pages) - 1))
        head = f"<b>{c['cat']}</b>\n<i>{c['about']}</i>"
        if len(pages) > 1:
            head += f"  ·  стр. {pg + 1}/{len(pages)}"
        text = head + "\n\n" + "\n\n".join(pages[pg])
        nav = []
        if pg > 0:
            nav.append(("◀️ Назад", f"bx:{i}:{pg - 1}"))
        if pg < len(pages) - 1:
            nav.append(("Ещё ▶️", f"bx:{i}:{pg + 1}"))
        cats = []
        if i > 0:
            cats.append(("⏮ " + C.TOOLBOX[i - 1]["cat"], f"bx:{i - 1}:0"))
        if i < len(C.TOOLBOX) - 1:
            cats.append((C.TOOLBOX[i + 1]["cat"] + " ⏭", f"bx:{i + 1}:0"))
        return text, kb([nav, cats, [("🧰 Все категории", "box")], BACK])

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
# ----------------------------------------------------------------- статистика пользователей
# Список пользователей хранится в Telegram: файл users.json, закреплённый в чате владельца с ботом.
# Так он не пропадает, когда бесплатный сервер перезапускается.
import io
import json
import time
import threading

_users = {}          # "id" -> {"n": имя, "u": юзернейм, "t": когда пришёл}
_users_lock = threading.Lock()
_users_loaded = False
_store_msg_id = None
_owner_id = None


def owner_id():
    """Владелец = OWNER_ID из настроек или создатель канала."""
    global _owner_id
    if _owner_id:
        return _owner_id
    env = os.environ.get("OWNER_ID", "").strip()
    if env.isdigit():
        _owner_id = int(env)
        return _owner_id
    try:
        for a in bot.get_chat_administrators(CHANNEL_ID):
            if a.status == "creator":
                _owner_id = a.user.id
                return _owner_id
    except Exception as e:
        logging.warning("Не могу узнать владельца канала: %s", e)
    return None


def load_users():
    global _users_loaded, _store_msg_id
    if _users_loaded:
        return
    oid = owner_id()
    if not oid:
        return
    try:
        pm = bot.get_chat(oid).pinned_message
        if pm and pm.document and pm.document.file_name == "users.json":
            raw = bot.download_file(bot.get_file(pm.document.file_id).file_path)
            _users.update(json.loads(raw.decode("utf-8")))
            _store_msg_id = pm.message_id
        _users_loaded = True
        logging.info("Загружено пользователей: %s", len(_users))
    except Exception as e:
        # владелец ещё не писал боту — попробуем позже
        logging.warning("Не удалось загрузить список пользователей: %s", e)


def save_users():
    global _store_msg_id
    oid = owner_id()
    if not oid:
        return
    data = json.dumps(_users, ensure_ascii=False).encode("utf-8")
    doc = types.InputFile(io.BytesIO(data), file_name="users.json")
    caption = f"📊 База пользователей бота (не удаляй и не открепляй). Всего: {len(_users)}"
    try:
        if _store_msg_id:
            bot.edit_message_media(types.InputMediaDocument(doc, caption=caption), oid, _store_msg_id)
            return
    except Exception as e:
        if "not modified" in str(e):
            return
        logging.warning("Не удалось обновить файл, создаю новый: %s", e)
    msg = bot.send_document(oid, types.InputFile(io.BytesIO(data), file_name="users.json"),
                            caption=caption, disable_notification=True)
    _store_msg_id = msg.message_id
    try:
        bot.pin_chat_message(oid, msg.message_id, disable_notification=True)
    except Exception as e:
        logging.warning("Не удалось закрепить файл: %s", e)


def track(user):
    """Запоминаем пользователя. Новый — сохраняем и пишем владельцу."""
    if user is None or user.is_bot:
        return
    with _users_lock:
        load_users()
        if not _users_loaded:
            return
        key = str(user.id)
        if key in _users:
            return
        name = " ".join(x for x in [user.first_name, user.last_name] if x)
        _users[key] = {"n": name, "u": user.username or "", "t": int(time.time())}
        total = len(_users)
        try:
            save_users()
        except Exception as e:
            logging.warning("Не удалось сохранить пользователей: %s", e)
    oid = owner_id()
    if oid and user.id != oid:
        uname = f" @{user.username}" if user.username else ""
        try:
            bot.send_message(oid, f"🆕 Новый пользователь: <b>{html.escape(name)}</b>{uname}\n👥 Всего: <b>{total}</b>",
                             disable_notification=True)
        except Exception:
            pass


def stats_text():
    now = time.time()
    day = sum(1 for u in _users.values() if now - u["t"] < 86400)
    week = sum(1 for u in _users.values() if now - u["t"] < 7 * 86400)
    last = sorted(_users.values(), key=lambda u: u["t"], reverse=True)[:10]
    lines = []
    for u in last:
        who = html.escape(u["n"] or "без имени") + (f" @{u['u']}" if u["u"] else "")
        lines.append(f"• {who} — {time.strftime('%d.%m %H:%M', time.gmtime(u['t'] + 2 * 3600))}")
    return ("📊 <b>Статистика MAISON VIBE</b>\n\n"
            f"👥 Всего пользователей: <b>{len(_users)}</b>\n"
            f"📅 За 24 часа: <b>{day}</b>\n"
            f"🗓 За 7 дней: <b>{week}</b>\n\n"
            "<b>Последние 10:</b>\n" + ("\n".join(lines) or "пока никого"))


# ----------------------------------------------------------------- платный доступ
# Кто ввёл ключ — помечается в том же users.json ("k": 1), поэтому доступ не пропадает.
_paid = set()


def has_access(user_id):
    if user_id in _paid or user_id == owner_id():
        return True
    with _users_lock:
        load_users()
        rec = _users.get(str(user_id))
    if rec and rec.get("k"):
        _paid.add(user_id)
        return True
    return False


def try_activate(chat_id, user, text):
    """Если в тексте есть ключ — проверяет и включает доступ. Возвращает True, если ключ был."""
    key = keys.find_key(text)
    if not key:
        return False
    buyer = keys.owner_of(key)
    if buyer is None:
        bot.send_message(chat_id, C.KEY_BAD, reply_markup=lock_markup())
        return True
    if buyer != user.id:
        bot.send_message(chat_id, C.KEY_OTHER, reply_markup=lock_markup())
        return True
    first_time = user.id not in _paid
    _paid.add(user.id)
    with _users_lock:
        load_users()
        rec = _users.setdefault(str(user.id), {
            "n": " ".join(x for x in [user.first_name, user.last_name] if x),
            "u": user.username or "", "t": int(time.time())})
        if not rec.get("k"):
            rec["k"] = 1
            try:
                save_users()
            except Exception as e:
                logging.warning("Не удалось сохранить ключ: %s", e)
    bot.send_message(chat_id, C.KEY_OK, reply_markup=main_menu())
    oid = owner_id()
    if first_time and oid and user.id != oid:
        uname = f" @{user.username}" if user.username else ""
        try:
            bot.send_message(oid, f"🔑 Активировал доступ: <b>{html.escape(user.first_name or '')}</b>{uname}",
                             disable_notification=True)
        except Exception:
            pass
    return True


def send_screen(chat_id, user_id, key, user=None):
    track(user)
    if not is_subscribed(user_id):
        send_gate(chat_id)
        return
    locked = not has_access(user_id)
    if locked and key not in FREE_SCREENS:
        key = "lock"
    text, markup = screen(key, locked)
    bot.send_message(chat_id, text, reply_markup=markup, disable_web_page_preview=True)


@bot.message_handler(commands=["stats"])
def cmd_stats(m):
    if m.from_user.id != owner_id():
        return on_text(m)
    with _users_lock:
        load_users()
    bot.send_message(m.chat.id, stats_text())


@bot.message_handler(commands=["start", "menu", "help"])
def cmd_start(m):
    # Ссылка из бота оплаты вида t.me/Bot?start=MV-... — сразу включаем доступ
    parts = m.text.split(maxsplit=1)
    if len(parts) > 1 and try_activate(m.chat.id, m.from_user, parts[1]):
        track(m.from_user)
        return
    send_screen(m.chat.id, m.from_user.id, "menu", m.from_user)


@bot.message_handler(commands=["course"])
def cmd_course(m):
    send_screen(m.chat.id, m.from_user.id, "course", m.from_user)


@bot.message_handler(commands=["tools"])
def cmd_tools(m):
    send_screen(m.chat.id, m.from_user.id, "tools", m.from_user)


@bot.message_handler(commands=["prompts"])
def cmd_prompts(m):
    send_screen(m.chat.id, m.from_user.id, "prompts", m.from_user)


@bot.callback_query_handler(func=lambda c: True)
def on_button(c):
    chat_id, msg_id = c.message.chat.id, c.message.message_id
    track(c.from_user)
    if not is_subscribed(c.from_user.id):
        try:
            bot.answer_callback_query(c.id, C.SUB_NOT_YET, show_alert=(c.data == "checksub"))
        except Exception:
            pass
        if c.data != "checksub":
            send_gate(chat_id)
        return
    data = "menu" if c.data == "checksub" else c.data
    locked = not has_access(c.from_user.id)
    if locked and data not in FREE_SCREENS:
        data = "lock"
    try:
        text, markup = screen(data, locked)
        bot.edit_message_text(text, chat_id, msg_id, reply_markup=markup, disable_web_page_preview=True)
    except telebot.apihelper.ApiTelegramException as e:
        if "message is not modified" not in str(e):
            # старое сообщение нельзя изменить — шлём новое
            text, markup = screen(data, locked)
            bot.send_message(chat_id, text, reply_markup=markup, disable_web_page_preview=True)
    finally:
        try:
            bot.answer_callback_query(c.id, "Доступ открыт 🔓" if c.data == "checksub" else None)
        except Exception:
            pass


@bot.message_handler(content_types=["text"])
def on_text(m):
    track(m.from_user)
    if try_activate(m.chat.id, m.from_user, m.text):
        return
    if not is_subscribed(m.from_user.id):
        send_gate(m.chat.id)
        return
    if not has_access(m.from_user.id):
        text, markup = screen("lock", True)
        bot.send_message(m.chat.id, text, reply_markup=markup)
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
def start_shop():
    """Запускает бота оплаты, если в настройках есть SHOP_TOKEN."""
    global SHOP_USERNAME
    if not shop.bot:
        logging.info("SHOP_TOKEN не задан — бот оплаты выключен")
        return False
    try:
        SHOP_USERNAME = shop.bot.get_me().username
        shop.setup(owner_id, bot.get_me().username)
        logging.info("Бот оплаты @%s подключён", SHOP_USERNAME)
        return True
    except Exception as e:
        logging.warning("Не удалось запустить бота оплаты: %s", e)
        return False


if __name__ == "__main__":
    set_commands()
    shop_on = start_shop()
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

        if shop_on:
            shop_path = "/shop/" + shop.TOKEN.split(":")[0]

            @app.route(shop_path, methods=["POST"])
            def shop_hook():
                update = telebot.types.Update.de_json(request.get_data().decode("utf-8"))
                shop.bot.process_new_updates([update])
                return "ok"

            shop.bot.remove_webhook()
            shop.bot.set_webhook(url=public_url.rstrip("/") + shop_path)
            logging.info("Shop webhook set")
        app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
    else:
        # Режим компьютера: бот сам спрашивает Telegram о новых сообщениях
        bot.remove_webhook()
        if shop_on:
            shop.bot.remove_webhook()
            threading.Thread(target=shop.bot.infinity_polling, kwargs={"skip_pending": True}, daemon=True).start()
        logging.info("Бот запущен. Не закрывай это окно.")
        bot.infinity_polling(skip_pending=True)
