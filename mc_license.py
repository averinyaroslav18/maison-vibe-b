# -*- coding: utf-8 -*-
"""
Выпуск ключей MaisonCode прямо в боте оплаты — так же, как это делает MaisonKeygen.

Нужны две переменные в Render (Environment):
  KEYGEN_KEY       — содержимое файла private.enc (в виде текста base64)
  KEYGEN_PASSWORD  — пароль владельца от MaisonKeygen
Секретный ключ расшифровывается один раз при запуске и проверяется: он должен подходить к MaisonCode.
Если переменных нет или пароль неверный — бот не выдаёт ключи сам, а присылает заявку владельцу.
"""
import os
import json
import base64
import hashlib
import secrets
import logging
from datetime import date

MAGIC = b"MKG1"
LONG_TERM = "2099-12-31"
EXPECTED_PUB = "0ooJd3aWOynmFtg8McG9BjY5qkZ1rhUENz/SlTkmtm4="   # открытый ключ, вшитый в MaisonCode
NAME_RE = r"[\w.\-]{3,32}"                                      # такое же правило, как в MaisonCode

_signer = None
_tried = False


def _b64u(x):
    return base64.urlsafe_b64encode(x).decode().rstrip("=")


def _unseal(blob, pw):
    from cryptography.fernet import Fernet
    if blob[:4] != MAGIC:
        raise ValueError("это не файл private.enc")
    k = base64.urlsafe_b64encode(hashlib.scrypt(pw.encode(), salt=blob[4:20], n=2 ** 15, r=8, p=1,
                                                dklen=32, maxmem=64 * 1024 * 1024))
    return Fernet(k).decrypt(blob[20:])


def signer():
    """Возвращает секретный ключ подписи или None, если он не настроен."""
    global _signer, _tried
    if _tried:
        return _signer
    _tried = True
    raw, pw = os.environ.get("KEYGEN_KEY", "").strip(), os.environ.get("KEYGEN_PASSWORD", "")
    if not raw or not pw:
        logging.info("KEYGEN_KEY / KEYGEN_PASSWORD не заданы — ключи парсера выдаёт владелец вручную")
        return None
    try:
        from cryptography.hazmat.primitives import serialization as S
        key = S.load_pem_private_key(_unseal(base64.b64decode(raw), pw), None)
        pub = base64.b64encode(key.public_key().public_bytes(S.Encoding.Raw, S.PublicFormat.Raw)).decode()
        if pub != EXPECTED_PUB:
            raise ValueError("ключ не подходит к MaisonCode")
        _signer = key
        logging.info("Кейген MaisonCode подключён — ключи выдаются автоматически")
    except Exception as e:
        logging.error("Кейген MaisonCode не подключился (проверь KEYGEN_KEY и KEYGEN_PASSWORD): %s", e)
    return _signer


def issue(account, plan="Pro"):
    """Ключ навсегда для имени аккаунта (без привязки к компьютеру). None — если кейген не настроен."""
    key = signer()
    if not key:
        return None
    body = {"holder": account, "account": account, "plan": plan, "issued": str(date.today()),
            "expires": LONG_TERM, "id": secrets.token_hex(4)}
    payload = json.dumps(body, ensure_ascii=False).encode()
    return _b64u(payload) + "." + _b64u(key.sign(payload))
