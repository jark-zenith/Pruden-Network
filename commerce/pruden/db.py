"""SQLite storage."""
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS packages (
    id INTEGER PRIMARY KEY,
    category TEXT NOT NULL CHECK (category IN ('data','airtime','sms')),
    name TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price > 0),          -- KES, whole shillings
    amount INTEGER NOT NULL,                            -- MB for data, KES for airtime, count for sms
    validity_hours INTEGER NOT NULL DEFAULT 24,
    active INTEGER NOT NULL DEFAULT 1,
    sort INTEGER NOT NULL DEFAULT 0,
    delivery TEXT NOT NULL DEFAULT 'manual',  -- manual: owner sends from own line; auto: API/router
    ussd TEXT NOT NULL DEFAULT ''             -- manual dial code; blank = default for the category
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    ref TEXT UNIQUE NOT NULL,
    phone TEXT NOT NULL,          -- payer
    recipient TEXT NOT NULL,      -- who receives airtime (same as payer otherwise)
    package_id INTEGER NOT NULL REFERENCES packages(id),
    amount INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending, paid, fulfilled, failed
    checkout_id TEXT UNIQUE,
    receipt TEXT UNIQUE,
    note TEXT DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS vouchers (
    code TEXT PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    package_id INTEGER NOT NULL REFERENCES packages(id),
    kind TEXT NOT NULL,           -- data | sms
    balance INTEGER NOT NULL,     -- MB or sms remaining
    created_at REAL NOT NULL,
    activated_at REAL,
    expires_at REAL
);
CREATE TABLE IF NOT EXISTS sms_log (
    id INTEGER PRIMARY KEY,
    voucher TEXT NOT NULL,
    recipient TEXT NOT NULL,
    message TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

STARTER_PACKAGES = [
    ("data", "1 Hour 200MB", 10, 200, 1),
    ("data", "Daily 1GB", 50, 1024, 24),
    ("data", "Weekly 5GB", 250, 5120, 24 * 7),
    ("data", "Monthly 20GB", 900, 20480, 24 * 30),
    ("airtime", "Airtime KES 20", 20, 20, 0),
    ("airtime", "Airtime KES 50", 50, 50, 0),
    ("airtime", "Airtime KES 100", 100, 100, 0),
    ("sms", "20 SMS", 10, 20, 24),
    ("sms", "200 SMS Weekly", 50, 200, 24 * 7),
]


class DB:
    def __init__(self, path):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.RLock()
        self.conn.executescript(SCHEMA)
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(packages)")}
        if "delivery" not in cols:   # upgrade databases created by version 0.1
            self.conn.execute("ALTER TABLE packages ADD COLUMN delivery TEXT NOT NULL DEFAULT 'manual'")
            self.conn.execute("ALTER TABLE packages ADD COLUMN ussd TEXT NOT NULL DEFAULT ''")
        if not self.one("SELECT 1 FROM packages LIMIT 1"):
            for i, (cat, name, price, amount, hours) in enumerate(STARTER_PACKAGES):
                self.run("INSERT INTO packages(category,name,price,amount,validity_hours,sort) "
                         "VALUES (?,?,?,?,?,?)", (cat, name, price, amount, hours, i))

    def run(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args)

    def one(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).fetchone()

    def all(self, sql, args=()):
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def tx(self):
        """Use as `with db.tx():` for atomic multi-step updates."""
        return _Tx(self)

    def setting(self, key, default=None):
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.run("INSERT INTO settings(key,value) VALUES(?,?) "
                 "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


class _Tx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        self.db.conn.execute("BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, exc_type, *_):
        try:
            self.db.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.db.lock.release()


def now():
    return time.time()
