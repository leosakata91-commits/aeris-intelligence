"""A deterministic retail sandbox. Sales amounts are integer fen."""

import os
import random
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta

END = date(2026, 12, 24)
DAYS = 112
# sku, name, unit price (yuan), cost (yuan), lead days, batch, available, baseline
CATALOG = [
    ("AU01", "降噪耳机", 399, 180, 6, 5, 28, 12),
    ("KB02", "机械键盘", 329, 150, 8, 4, 36, 9),
    ("MS03", "无线鼠标", 139, 60, 5, 10, 130, 14),
    ("SP04", "蓝牙音箱", 269, 120, 7, 5, 155, 7),
    ("PW05", "磁吸充电宝", 179, 80, 6, 5, 22, 10),
    ("CB06", "快充数据线", 39, 10, 4, 20, 190, 24),
    ("WS07", "运动手表", 599, 310, 9, 2, 79, 4),
    ("ST08", "折叠支架", 89, 30, 5, 10, 166, 11),
    ("HB09", "扩展坞", 229, 110, 8, 5, 52, 6),
    ("CH10", "氮化镓充电器", 159, 70, 5, 5, 213, 14),
    ("LT11", "屏幕挂灯", 199, 90, 7, 5, 89, 5),
    ("CM12", "高清摄像头", 299, 160, 7, 2, 20, 4),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock(
 sku TEXT PRIMARY KEY, name TEXT UNIQUE, price INTEGER, cost INTEGER,
 lead INTEGER, batch INTEGER, available INTEGER CHECK(available>=0),
 inbound INTEGER DEFAULT 0 CHECK(inbound>=0));
CREATE TABLE IF NOT EXISTS orders(
 id INTEGER PRIMARY KEY, day TEXT, sku TEXT REFERENCES stock,
 qty INTEGER, paid INTEGER, event TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS orders_day ON orders(day,sku);
CREATE TABLE IF NOT EXISTS refunds(
 id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders,
 amount INTEGER, success INTEGER);
CREATE INDEX IF NOT EXISTS refund_lookup ON refunds(order_id);
CREATE TABLE IF NOT EXISTS plans(
 id INTEGER PRIMARY KEY, token TEXT UNIQUE, budget INTEGER, snapshot TEXT,
 state TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit(
 id INTEGER PRIMARY KEY, plan INTEGER REFERENCES plans,
 state TEXT, happened TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(plan,state));
"""


@contextmanager
def session(write=False):
    db = sqlite3.connect(os.getenv("SHOPFLOW_DB", "demo.db"), timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()


def initialize():
    rng = random.Random(931)
    with session(True) as db:
        for statement in SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)
        if db.execute("SELECT count(*) FROM stock").fetchone()[0]:
            return
        for sku, name, price, cost, lead, batch, available, base in CATALOG:
            db.execute(
                "INSERT INTO stock VALUES(?,?,?,?,?,?,?,0)",
                (sku, name, price, cost, lead, batch, available),
            )
            for offset in reversed(range(DAYS)):
                day = END - timedelta(days=offset)
                factor = 1.45 if day.weekday() >= 5 else 1
                if offset < 7 and sku in ("AU01", "KB02"):
                    factor *= 0.48
                if day.month == day.day == 11:
                    factor *= 2.6
                count = round(base * factor * rng.uniform(0.67, 1.33))
                for _ in range(count):
                    qty = rng.choice([1, 1, 1, 1, 2])
                    paid = qty * price * rng.choice([90, 100, 100, 100])
                    oid = db.execute(
                        "INSERT INTO orders(day,sku,qty,paid) VALUES(?,?,?,?)",
                        (day.isoformat(), sku, qty, paid),
                    ).lastrowid
                    if rng.random() < (0.32 if sku == "PW05" and offset < 7 else 0.09):
                        for part in rng.sample([20, 30, 50], rng.choice([1, 1, 2])):
                            db.execute(
                                "INSERT INTO refunds(order_id, amount, success) VALUES(?,?,?)",
                                (oid, paid * part // 100, rng.random() > 0.12),
                            )
