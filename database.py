"""Подключение к PostgreSQL, создание структуры БД и хеширование паролей."""
import configparser
import hashlib
import hmac
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

BASE_DIR = Path(__file__).resolve().parent


def connect():
    """Открывает соединение по параметрам из config.ini."""
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(BASE_DIR / "config.ini", encoding="utf-8")
    if not cfg.has_section("postgresql"):
        raise ValueError("В config.ini не найден раздел [postgresql].")
    params = dict(cfg["postgresql"])
    params.setdefault("connect_timeout", "5")
    return psycopg.connect(**params,
                           autocommit=True, row_factory=dict_row)


def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return salt.hex() + "$" + digest.hex()


def check_password(password, stored):
    salt = bytes.fromhex(stored.split("$")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def init_db(conn):
    """Создаёт таблицы, а при первом запуске - зоны, категории и администратора."""
    conn.execute((BASE_DIR / "schema.sql").read_text(encoding="utf-8"))
    if conn.execute("SELECT count(*) AS n FROM users").fetchone()["n"]:
        return
    with conn.transaction():
        conn.execute("INSERT INTO users (login, password_hash, full_name, role_id) "
                     "VALUES ('admin', %s, 'Администратор', 1)",
                     (hash_password("admin123"),))
        for zone in (("Центр", 100), ("Ближняя", 150), ("Дальняя", 250)):
            conn.execute("INSERT INTO zones (name, price) VALUES (%s, %s)", zone)
        for name in ("Пицца", "Бургеры", "Суши", "Напитки", "Десерты"):
            conn.execute("INSERT INTO categories (name) VALUES (%s)", (name,))