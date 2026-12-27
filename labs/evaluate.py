"""Reproduce metrics on an isolated copy, without modifying the working store."""

import itertools
import json
import os
import random
from tempfile import TemporaryDirectory
from unittest.mock import patch

from insights import allocate, inventory, sales, timeline
from store import initialize, session


def verify(db):
    # Cross-check against two independent totals (no join).
    for days in (7, 14, 28):
        s = sales(db, days)
        dates = timeline(2 * days)
        for key, window in (("previous", dates[:days]), ("current", dates[days:])):
            args = window[0], window[-1]
            gross = db.execute(
                "SELECT sum(paid) FROM orders WHERE day BETWEEN ? AND ?", args
            ).fetchone()[0]
            refunds = db.execute(
                """SELECT sum(amount) FROM refunds WHERE success AND order_id IN
                                    (SELECT id FROM orders WHERE day BETWEEN ? AND ?)""",
                args,
            ).fetchone()[0]
            assert s[key]["net"] == gross - refunds
        assert (
            sum(v for _, v in s["changes"])
            == s["current"]["net"] - s["previous"]["net"]
        )
    items = inventory(db)
    observed = sum(p["observed"] for p in items)
    wape = {
        m: round(100 * sum(p["errors"][m] for p in items) / observed, 2)
        for m in ("mean14", "weekday")
    }
    return {
        "orders": db.execute("SELECT count(*) FROM orders").fetchone()[0],
        "refund_rows": db.execute("SELECT count(*) FROM refunds").fetchone()[0],
        "multi_success": db.execute("""SELECT count(*) FROM
                  (SELECT order_id FROM refunds WHERE success GROUP BY order_id HAVING count(*)>1)
                  """).fetchone()[0],
        "windows_checked": 6,
        "sku_week_folds": len(items) * 4,
        "wape_percent": wape,
        "weekly_net_fen": sales(db, 7)["current"]["net"],
        "spend_yuan": allocate(items, 20000)["spent"],
    }


def exhaustive(n=100):
    rnd = random.Random(77)
    for _ in range(n):
        budget = rnd.randrange(121)
        items = [
            {
                "sku": str(i),
                "name": str(i),
                "price": rnd.randint(11, 20),
                "cost": rnd.randint(1, 10),
                "batch": rnd.randint(1, 4),
                "gap": rnd.randrange(9),
            }
            for i in range(4)
        ]
        opts = [range(0, p["gap"] + p["batch"], p["batch"]) for p in items]
        oracle = (0, 0)
        for cart in itertools.product(*opts):
            cost = sum(q * p["cost"] for q, p in zip(cart, items))
            if cost <= budget:
                gain = sum(
                    min(q, p["gap"]) * (p["price"] - p["cost"])
                    for q, p in zip(cart, items)
                )
                oracle = max(oracle, (gain, -cost))
        result = allocate(items, budget)
        assert (result["score"], -result["spent"]) == oracle
    return n


if __name__ == "__main__":
    with (
        TemporaryDirectory() as tmp,
        patch.dict(os.environ, SHOPFLOW_DB=tmp + "/sandbox.db"),
    ):
        initialize()
        with session() as db:
            print(
                json.dumps(dict(verify(db), brute_force_cases=exhaustive()), indent=2)
            )
