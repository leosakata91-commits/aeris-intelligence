"""Every mutation runs under a single SQLite write transaction."""

import json

from fastapi import HTTPException

from insights import allocate, inventory
from store import END


def conflict(reason):
    raise HTTPException(409, reason)


def preview(db, budget):
    items = inventory(db)
    plan = allocate(items, budget)
    # Include all inventory, even non-selected SKUs: a sale can change priorities.
    plan["basis"] = basis(items)
    return plan


def basis(items):
    return [
        [p["sku"], p["available"], p["inbound"], p["target"], p["cost"]] for p in items
    ]


def view(row):
    return {
        **json.loads(row["snapshot"]),
        "id": row["id"],
        "state": row["state"],
        "created": row["created"],
    }


def draft(db, token, budget, expected):
    row = db.execute("SELECT * FROM plans WHERE token=?", (token,)).fetchone()
    if row:
        cached = view(row)
        if row["budget"] != budget or cached["basis"] != expected:
            conflict("请求号已被不同方案使用")
        return cached
    plan = preview(db, budget)
    if plan["basis"] != expected:
        conflict("库存已变化，请刷新方案")
    if not plan["lines"]:
        conflict("无可执行采购明细")
    pid = db.execute(
        "INSERT INTO plans(token,budget,snapshot,state) VALUES(?,?,?,'pending')",
        (token, budget, json.dumps(plan)),
    ).lastrowid
    db.execute("INSERT INTO audit(plan,state) VALUES(?,'pending')", (pid,))
    return dict(plan, id=pid, state="pending")


def advance(db, pid, action):
    row = db.execute("SELECT * FROM plans WHERE id=?", (pid,)).fetchone()
    if not row:
        raise HTTPException(404, "申请不存在")
    p = view(row)
    if p["state"] == action:
        return p
    required = "approved" if action == "received" else "pending"
    if p["state"] != required:
        conflict("该申请的当前状态不允许此操作")
    if action == "approved" and preview(db, row["budget"]) != json.loads(
        row["snapshot"]
    ):
        conflict("库存或建议已变化，请驳回旧申请并重新计算")
    for line in p["lines"]:
        n, sku = line["qty"], line["sku"]
        if action == "approved":
            db.execute("UPDATE stock SET inbound=inbound+? WHERE sku=?", (n, sku))
        if action == "received":
            db.execute(
                "UPDATE stock SET inbound=inbound-?, available=available+? WHERE sku=?",
                (n, n, sku),
            )
    db.execute("UPDATE plans SET state=? WHERE id=?", (action, pid))
    db.execute("INSERT INTO audit(plan,state) VALUES(?,?)", (pid, action))
    return dict(p, state=action)


def sell(db, event, sku, qty):
    old = db.execute("SELECT * FROM orders WHERE event=?", (event,)).fetchone()
    if old:
        if (old["sku"], old["qty"]) != (sku, qty):
            conflict("订单事件内容冲突")
        return {"id": old["id"]}
    changed = db.execute(
        "UPDATE stock SET available=available-? WHERE sku=? AND available>=?",
        (qty, sku, qty),
    )
    if not changed.rowcount:
        conflict("SKU 不存在或库存不足")
    oid = db.execute(
        """INSERT INTO orders(day,sku,qty,paid,event)
                        SELECT ?,sku,?,price*100*?,? FROM stock WHERE sku=?""",
        (END.isoformat(), qty, qty, event, sku),
    ).lastrowid
    return {"id": oid}
