"""Read-only order triage. No database, model or transport dependencies."""

from collections import Counter
from datetime import datetime, timezone, timedelta

CLOSED = {
    "已取消",
    "已完成",
    "已关闭",
    "已发货",
    "取消",
    "已退款",
    "CANCELLED",
    "CANCELED",
    "SHIPPED",
    "DELIVERED",
}
PAID = {"已支付", "PAID", "Paid"}


def timestamp(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, TypeError):
        return None


def units(row, key, default=None):
    n = row.get(key, default)
    if type(n) is not int or n < 0:
        raise ValueError(key)
    return n


def balance(p):
    free = units(p, "stock") - units(p, "reserved", 0) - units(p, "quarantined", 0)
    if free < 0:
        raise ValueError("negative balance")
    return min(free, units(p, "available", free))


def demand(order):
    need = Counter()
    for line in order.get("lines") or []:
        if not isinstance(line, dict):
            raise ValueError("malformed line")
        qty = units(line, "quantity")
        finished = units(line, "cancelled", 0) + units(line, "shipped", 0)
        held = units(line, "reserved", 0)
        if finished + held > qty:
            raise ValueError("invalid order quantities")
        if qty == finished:
            continue
        sku = line.get("sku")
        if not isinstance(sku, str) or not sku.strip() or line.get("mapped") is False:
            raise ValueError("unknown sku")
        need[sku] += qty - finished - held
    return need


def scan(state, scope="all", hours=12, limit=10, now=None, percent=100):
    """Greedy, all-or-nothing per order, ordered by deadline then stable id.
    A shop filter models demand of this shop alone against the shared balance.
    """
    now = now or datetime.now(timezone.utc)
    if (
        any(type(v) is not int for v in (hours, limit, percent))
        or percent not in (10, 50, 100)
        or now.tzinfo is None
        or hours not in (6, 12, 24, 48)
        or not 1 <= limit <= 30
    ):
        raise ValueError("Invalid scan options")
    shops = {s["id"] for s in state["shops"]}
    if scope != "all" and scope not in shops:
        raise ValueError("Unknown shop")
    orders = [
        o
        for o in state["orders"]
        if o.get("shopId") in shops
        and scope in ("all", o["shopId"])
        and o.get("status") not in CLOSED
    ]
    counts = Counter(o["id"] for o in orders)
    available = {}
    for product in state["products"]:
        sku = product.get("sku")
        if not isinstance(sku, str) or not sku.strip():
            continue
        try:
            available[sku] = (
                balance(product) * percent // 100 if sku not in available else None
            )
        except ValueError:
            available[sku] = None
    far = datetime.max.replace(tzinfo=timezone.utc)
    rows = []
    for order in sorted(
        orders, key=lambda o: (timestamp(o.get("deadline")) or far, o["id"])
    ):
        due = timestamp(order.get("deadline"))
        shortage = {}
        reasons = []
        oid = order["id"]
        if counts[oid] != 1 or order.get("syncConflict"):
            reasons.append("同步冲突")
        if order.get("paymentStatus") not in PAID:
            reasons.append("付款待核实")
        if not due:
            reasons.append("时限待核实")
        try:
            need = demand(order)
            if not order.get("lines"):
                raise ValueError("empty")
            if not need:
                continue
            if any(available.get(sku) is None for sku in need):
                raise ValueError("unverified inventory")
        except (ValueError, TypeError):
            reasons.append("明细或库存待核实")
        check = order.get("reviewReadiness") or {}
        if order.get("status") == "待审核" and check.get("eligible") is not True:
            reasons.append("审单预检未通过")
        if not reasons:
            shortage = {
                s: n - available[s] for s, n in need.items() if n > available[s]
            }
            if not shortage:
                for sku, qty in need.items():
                    available[sku] -= qty
        kind = "verify" if reasons else "short" if shortage else "covered"
        urgent = bool(due and due <= now + timedelta(hours=hours))
        rows.append(
            dict(
                order=oid,
                shop=order["shopId"],
                due=due.isoformat() if due else None,
                urgent=urgent,
                late=bool(due and due < now),
                kind=kind,
                reasons=reasons,
                shortage=shortage,
            )
        )
    rows.sort(key=lambda row: (not row["urgent"], row["kind"] == "covered"))
    return dict(
        scope=scope,
        hours=hours,
        percent=percent,
        at=now.isoformat(),
        readOnly=True,
        summary={
            k: sum(r["kind"] == k for r in rows) for k in ("verify", "short", "covered")
        },
        total=len(rows),
        urgent=sum(r["urgent"] for r in rows),
        items=rows[:limit],
        truncated=len(rows) > limit,
    )
