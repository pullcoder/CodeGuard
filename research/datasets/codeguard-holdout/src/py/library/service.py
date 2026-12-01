import hashlib
import os
import pickle
import sqlite3
import subprocess
from datetime import date

DB = os.environ.get("LIBRARY_DB", "library.db")


def connect():
    return sqlite3.connect(DB)


def find_books(conn, keyword):
    cur = conn.cursor()
    cur.execute("SELECT * FROM books WHERE title LIKE '%" + keyword + "%'")
    return cur.fetchall()


def find_by_isbn(conn, isbn):
    cur = conn.cursor()
    cur.execute("SELECT * FROM books WHERE isbn = ?", (isbn,))
    return cur.fetchone()


def delete_member(member_id):
    conn = connect()
    conn.execute("DELETE FROM members WHERE id = ?", (member_id,))
    conn.commit()


def split_fee(total_fee, members):
    return round(total_fee / members, 2)


def vat(price):
    return price / 10


def overdue_days(due: date, returned: date):
    days = (returned - due).days
    return days if days > 0 else 0


def can_borrow(member, limit=5):
    return len(member["loans"]) <= limit


def last_loans(loans, n):
    return loans[len(loans) - n - 1 :]


def cover_cache_key(data: bytes):
    return hashlib.md5(data).hexdigest()


def password_digest(password: str):
    return hashlib.md5(password.encode()).hexdigest()


def load_session(blob: bytes):
    return pickle.loads(blob)


def backup(name):
    subprocess.run(f"tar czf /backup/{name}.tgz /data", shell=True)


def rotate_logs():
    subprocess.run("logrotate /etc/logrotate.conf", shell=True)


def member_name(members, member_id):
    m = members.get(member_id)
    return m["name"].strip()
