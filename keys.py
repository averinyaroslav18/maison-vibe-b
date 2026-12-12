# -*- coding: utf-8 -*-
"""
Ключи доступа к MAISON VIBE.

Ключ привязан к Telegram-аккаунту покупателя: внутри зашит его ID и подпись.
Поэтому ключ нельзя подделать и нельзя отдать другу — у другого он не сработает.
Базы данных не нужно: курс-бот сам проверяет подпись.
"""
import os
import re
import hmac
import base64
import hashlib

_ALPH = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_RE = re.compile(r"MV-([0-9A-Z]{1,14})-([A-Z2-7]{10})")


def _secret():
    s = os.environ.get("KEY_SECRET", "").strip() or os.environ.get("BOT_TOKEN", "").strip()
    return s.encode("utf-8")


def _b36(n):
    out = ""
    while True:
        n, r = divmod(n, 36)
        out = _ALPH[r] + out
        if n == 0:
            return out


def _sig(uid):
    d = hmac.new(_secret(), f"course:{uid}".encode(), hashlib.sha256).digest()
    return base64.b32encode(d).decode()[:10]


def make_key(uid):
    """Ключ для пользователя с этим Telegram ID."""
    return f"MV-{_b36(int(uid))}-{_sig(int(uid))}"


def find_key(text):
    """Ищет ключ в тексте. Возвращает ключ (строкой) или None."""
    m = _RE.search((text or "").upper().replace(" ", ""))
    return m.group(0) if m else None


def owner_of(key):
    """Возвращает Telegram ID, для которого сделан ключ, или None, если ключ поддельный."""
    m = _RE.fullmatch(key or "")
    if not m:
        return None
    uid = int(m.group(1), 36)
    return uid if hmac.compare_digest(_sig(uid), m.group(2)) else None
