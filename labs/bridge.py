"""Read an authorized Voyager SQLite snapshot and plan offline with local policy data."""

import argparse
import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from insights import allocate


def read_inventory(path, tenant, merchant):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    snapshot = {}
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        rows = conn.execute(
            "SELECT data_json FROM merchant_products WHERE tenant_id=?", (tenant,)
        )
        for (raw,) in rows:
            product = json.loads(raw)
            if product.get("merchantId") != merchant:
                continue
            sku = product["sku"]
            numbers = [product[k] for k in ("stock", "reserved", "quarantined")]
            if any(type(n) is not int or n < 0 for n in numbers):
                raise ValueError(f"库存字段无效 {sku}")
            total, locked, isolated = numbers
            if not sku or sku in snapshot or total < locked + isolated:
                raise ValueError(f"重复 SKU 或库存不守恒 {sku}")
            snapshot[sku] = total - locked - isolated
    if not snapshot:
        raise ValueError("没有匹配的商家库存")
    return snapshot


def plan(snapshot, policies, budget):
    items, seen = [], set()
    for row in policies:
        sku = row["sku"]
        if sku not in snapshot or sku in seen:
            raise ValueError(f"未知或重复 SKU {sku}")
        seen.add(sku)
        target, inbound, price, cost, batch = (
            int(row[k]) for k in ("target", "inbound", "price", "cost", "batch")
        )
        if min(target, inbound) < 0 or not 0 < cost < price or batch < 1:
            raise ValueError("补货参数无效")
        gap = max(0, target - snapshot[sku] - inbound)
        items.append(
            {
                "sku": sku,
                "name": sku,
                "gap": gap,
                "price": price,
                "cost": cost,
                "batch": batch,
            }
        )
    if not items or not 0 <= budget <= 100000:
        raise ValueError("请检查预算和策略文件")
    return allocate(items, budget)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("db", "tenant", "merchant", "policy"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--budget", type=int, required=True)
    args = parser.parse_args()
    snapshot = read_inventory(args.db, args.tenant, args.merchant)
    with open(args.policy, encoding="utf-8-sig", newline="") as f:
        print(
            json.dumps(
                plan(snapshot, csv.DictReader(f), args.budget),
                ensure_ascii=False,
                indent=2,
            )
        )
