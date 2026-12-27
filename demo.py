"""ShopFlow offline demo. All input is synthetic. No accounts, network or write tools."""

import argparse
from datetime import datetime, timedelta
import json
from pathlib import Path
from itertools import product

from shopflow.engine import scan

NOW = datetime.fromisoformat("2026-12-27T09:00:00+08:00")
SHOPS = {"tm": "天猫旗舰店", "jd": "京东自营店", "dy": "抖音直播店"}


def order(oid, shop, hours, sku, qty, **extra):
    return {
        "id": oid,
        "shopId": shop,
        "deadline": (NOW + timedelta(hours=hours)).isoformat(),
        "paymentStatus": "已支付",
        "status": "待发货",
        "lines": [{"sku": sku, "quantity": qty}],
        **extra,
    }


def sample():
    return {
        "shops": [{"id": k, "name": name} for k, name in SHOPS.items()],
        "products": [
            {"sku": "BAG", "stock": 16, "reserved": 2, "quarantined": 2},
            {"sku": "CUP", "stock": 50, "reserved": 10},
        ],
        "orders": [
            order("TM-301", "tm", 8, "BAG", 4),
            order("JD-231", "jd", 4, "BAG", 5),
            order("JD-232", "jd", 13, "CUP", 3),
            order("DY-142", "dy", -1, "CUP", 1),
            order("TM-302", "tm", 30, "CUP", 1, paymentStatus="待确认"),
            order("DY-143", "dy", 18, "BAG", 2),
            order("JD-233", "jd", 3, "BAG", 7, status="已取消"),
        ],
    }


def export(path):
    """Precompute all 48 views with the exact Python tool used in the workspace."""
    state = sample()
    views = {}
    for scope, hours, percent in product(
        ["all", *SHOPS], (6, 12, 24, 48), (100, 50, 10)
    ):
        views[f"{scope}/{hours}/{percent}"] = scan(
            state, scope=scope, hours=hours, now=NOW, percent=percent
        )
    data = json.dumps({"shops": SHOPS, "views": views}, ensure_ascii=False)
    html = (Path(__file__).parent / "shopflow/preview.html").read_text(encoding="utf-8")
    with path.open("x", encoding="utf-8") as out:
        out.write(html.replace("/*DATA*/ null", data.replace("<", "\\u003c")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, help="New offline HTML file")
    args = parser.parse_args()
    if args.html:
        export(args.html)
        print(args.html.resolve())
    else:
        for percent in (100, 50, 10):
            result = scan(sample(), percent=percent, now=NOW)
            print(f"\n商序 ShopFlow · 可用 {percent}% · 共 {result['total']} 单")
            for row in result["items"]:
                print(
                    SHOPS[row["shop"]],
                    row["order"],
                    row["kind"],
                    row["shortage"] or "、".join(row["reasons"]),
                )
