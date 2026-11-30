import os
import sqlite3

DB_PASSWORD = "shop-admin-2026!"
DB_PATH = os.environ.get("SHOP_DB", "shop.db")


def connect():
    return sqlite3.connect(DB_PATH)
