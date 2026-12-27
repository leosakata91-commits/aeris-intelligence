"""Order cohorts, demand forecasts and constrained purchasing."""

from datetime import timedelta
from math import ceil

from store import DAYS, END


def timeline(n):
    return [(END - timedelta(days=i)).isoformat() for i in reversed(range(n))]


def sales(db, days):
    dates = timeline(2 * days)
    # Refunds belong to the original payment cohort, not the refund day.
    rows = db.execute(
        """
        WITH settled AS (
          SELECT order_id, sum(amount) refunded FROM refunds
          WHERE success=1 GROUP BY order_id
        )
        SELECT day, name, count(*) orders, sum(paid) gross,
               sum(coalesce(refunded,0)) refunds
        FROM orders o JOIN stock USING(sku)
        LEFT JOIN settled r ON r.order_id=o.id
        WHERE day BETWEEN ? AND ? GROUP BY day,name ORDER BY day
    """,
        (dates[0], dates[-1]),
    ).fetchall()
    trend = dict.fromkeys(dates, 0)
    totals = [{"orders": 0, "gross": 0, "refunds": 0, "net": 0} for _ in range(2)]
    change = {}
    for row in rows:
        current = row["day"] >= dates[days]
        t = totals[int(current)]
        for field in ("orders", "gross", "refunds"):
            t[field] += row[field]
        value = row["gross"] - row["refunds"]
        trend[row["day"]] += value
        t["net"] += value
        name = row["name"]
        change[name] = change.get(name, 0) + (value if current else -value)
    return {
        "previous": totals[0],
        "current": totals[1],
        "trend": trend,
        "changes": sorted(change.items(), key=lambda item: item[1]),
    }


def predict(history, horizon, model):
    if model == "weekday":
        return sum(history[-7 + i % 7] for i in range(horizon))
    return sum(history[-14:]) * horizon / 14


def evaluate(history, model):
    # Non-overlapping weekly holdouts, with only preceding observations available.
    folds = []
    for end in range(len(history) - 28, len(history), 7):
        actual = sum(history[end : end + 7])
        folds.append((abs(predict(history[:end], 7, model) - actual), actual))
    return folds


def inventory(db):
    dates = timeline(DAYS)
    data = {
        (s, d): q
        for s, d, q in db.execute(
            "SELECT sku,day,sum(qty) FROM orders GROUP BY sku,day"
        )
    }
    items = []
    for row in db.execute("SELECT * FROM stock ORDER BY sku"):
        p = dict(row)
        history = [data.get((p["sku"], d), 0) for d in dates]
        scores = {}
        for model in ("mean14", "weekday"):
            folds = evaluate(history, model)
            scores[model] = sum(x for x, _ in folds)
        best = min(scores, key=scores.get)
        rate = predict(history, 7, best) / 7
        horizon = p["lead"] + 7
        target = ceil(predict(history, horizon, best))
        gap = max(0, target - p["available"] - p["inbound"])
        p.update(
            model=best,
            errors=scores,
            observed=sum(history[-28:]),
            daily=round(rate, 2),
            target=target,
            gap=gap,
            cover=round(p["available"] / rate, 1) if rate else None,
            urgent=p["available"] < predict(history, p["lead"], best),
        )
        items.append(p)
    return sorted(
        items, key=lambda p: p["cover"] if p["cover"] is not None else float("inf")
    )


def allocate(items, budget):
    """Multiple-choice knapsack. Each SKU contributes one batch-count option.
    Exclude excess quantities from the objective. Tie-break on lower spending.
    """
    frontier = {0: (0, ())}
    for p in items:
        step = p["batch"]
        options = [
            (n, n * p["cost"], min(n, p["gap"]) * (p["price"] - p["cost"]))
            for n in range(0, min(p["gap"] + step, budget // p["cost"] + 1), step)
        ]
        candidates = {}
        for spent, (score, cart) in frontier.items():
            for n, cost, gain in options:
                key = cost + spent
                if key > budget:
                    break
                if key not in candidates or candidates[key][0] < score + gain:
                    candidates[key] = (score + gain, cart + (n,))
        # A cheaper state with equal or better score dominates all future choices.
        frontier = {}
        best = -1
        for key in sorted(candidates):
            if candidates[key][0] > best:
                frontier[key] = candidates[key]
                best = candidates[key][0]
    spent = max(frontier)
    score, cart = frontier[spent]
    lines = [
        {"sku": p["sku"], "name": p["name"], "qty": n, "cost": p["cost"] * n}
        for p, n in zip(items, cart)
        if n
    ]
    return {"budget": budget, "spent": spent, "score": score, "lines": lines}
