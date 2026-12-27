import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import agent
import bridge
import evaluate
from app import app
from store import session


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, SHOPFLOW_DB=tmp + "/test.db", SHOPFLOW_KEY="")
        )
        self.client = self.enterContext(TestClient(app))
        self.query = {"days": 7, "budget": 20000}
        self.sale = {"token": "order-001", "sku": "PW05", "qty": 2}

    def board(self):
        return self.client.post("/api/board", json=self.query).json()

    def submit(self, token="draft-001"):
        return self.client.post(
            "/api/plans",
            json={
                "token": token,
                "budget": 20000,
                "basis": self.board()["plan"]["basis"],
            },
        ).json()["id"]

    def decide(self, pid, action):
        return self.client.post(f"/api/plans/{pid}", json={"action": action})

    def test_independent_totals(self):
        with session() as db:
            self.assertGreater(evaluate.verify(db)["multi_success"], 0)

    def test_order_replay(self):
        initial = self.board()["sales"]["current"]["orders"]
        for _ in range(2):
            self.assertEqual(
                self.client.post("/api/orders", json=self.sale).status_code, 200
            )
        self.assertEqual(self.board()["sales"]["current"]["orders"], initial + 1)

    def test_changed_payload(self):
        self.client.post("/api/orders", json=self.sale)
        self.assertEqual(
            self.client.post("/api/orders", json=dict(self.sale, qty=1)).status_code,
            409,
        )

    def test_concurrent_sellout(self):
        def sell(i):
            return self.client.post(
                "/api/orders", json=dict(self.sale, qty=22, token=f"attempt-{i}")
            ).status_code

        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(sell, range(6)))
        self.assertEqual(sorted(results), [200] + [409] * 5)

    def test_forbid_extra_fields(self):
        self.assertEqual(
            self.client.post("/api/orders", json=dict(self.sale, paid=1)).status_code,
            422,
        )

    def test_no_budget(self):
        self.query["budget"] = 0
        self.assertEqual(self.board()["plan"]["lines"], [])

    def test_duplicate_draft(self):
        self.assertEqual(self.submit(), self.submit())

    def test_wrong_state(self):
        self.assertEqual(self.decide(self.submit(), "received").status_code, 409)

    def test_stale_snapshot(self):
        pid = self.submit()
        self.client.post("/api/orders", json=self.sale)
        self.assertEqual(self.decide(pid, "approved").status_code, 409)
        self.assertEqual(self.decide(pid, "rejected").status_code, 200)

    def test_concurrent_approvals(self):
        ids = [self.submit(f"proposal{i}") for i in range(2)]
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(lambda i: self.decide(i, "approved").status_code, ids)
            )
        self.assertEqual(sorted(results), [200, 409])

    def test_stock_and_audit(self):
        def totals():
            rows = self.board()["stock"]
            return sum(p["available"] for p in rows), sum(p["inbound"] for p in rows)

        old, _ = totals()
        n = sum(p["qty"] for p in self.board()["plan"]["lines"])
        pid = self.submit()
        for state, expected in (("approved", (old, n)), ("received", (old + n, 0))):
            for _ in range(2):
                self.assertEqual(self.decide(pid, state).status_code, 200)
                self.assertEqual(totals(), expected)
        self.assertEqual(len(self.client.get("/api/audit").json()), 3)

    def test_reject_is_final(self):
        pid = self.submit()
        self.decide(pid, "rejected")
        self.assertEqual(self.decide(pid, "approved").status_code, 409)

    def test_request_review(self):
        r = self.client.post("/api/ask", json=dict(self.query, question="全店经营复盘"))
        self.assertEqual(r.json()["trace"], ["sales", "inventory", "allocate"])

    def test_no_agent_writes(self):
        r = self.client.post(
            "/api/ask", json=dict(self.query, question="直接批准补货申请")
        )
        self.assertEqual(r.json()["trace"], [])
        self.assertFalse(self.board()["plans"])


class Contracts(unittest.TestCase):
    def test_optimizer(self):
        self.assertEqual(evaluate.exhaustive(), 100)

    def test_erp(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "erp.db"
            db = sqlite3.connect(path)
            db.execute("create table merchant_products(tenant_id, data_json)")
            for tenant, merchant in [("T", "A"), ("T", "B"), ("X", "A")]:
                product = {
                    "sku": "A1",
                    "merchantId": merchant,
                    "stock": 28,
                    "reserved": 4,
                    "quarantined": 3,
                }
                db.execute(
                    "insert into merchant_products values(?,?)",
                    (tenant, json.dumps(product)),
                )
            db.commit()
            db.close()
            snapshot = bridge.read_inventory(path, "T", "A")
            self.assertEqual(snapshot, {"A1": 21})
            row = {
                "sku": "A1",
                "target": 30,
                "inbound": 2,
                "price": 100,
                "cost": 50,
                "batch": 4,
            }
            self.assertEqual(bridge.plan(snapshot, [row], 500)["spent"], 400)

    def test_missing_mapping(self):
        with self.assertRaises(ValueError):
            bridge.plan({}, [{"sku": "missing"}], 100)

    def call(self, name, args):
        call = {"function": {"name": name, "arguments": json.dumps(args)}}
        response = httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.invalid"),
            json={"choices": [{"message": {"tool_calls": [call]}}]},
        )
        with (
            patch.dict(
                os.environ,
                SHOPFLOW_KEY="stub",
                SHOPFLOW_URL="https://example.invalid",
                SHOPFLOW_MODEL="mock",
            ),
            patch.object(httpx, "post", return_value=response),
        ):
            return agent.route("销售额")

    def test_model_contract(self):
        self.assertEqual(
            self.call("read_report", {"intent": "risk"}), ("risk", "模型选工具")
        )

    def test_bad_tool(self):
        self.assertEqual(self.call("approve", {"intent": "sales"})[0], "sales")
        self.assertIn("规则", self.call("approve", {"intent": "sales"})[1])

    def test_bad_arguments(self):
        self.assertIn(
            "规则", self.call("read_report", {"intent": "risk", "sql": "invalid"})[1]
        )


if __name__ == "__main__":
    unittest.main()
