from copy import deepcopy
from datetime import timedelta
import unittest

from demo import NOW, sample, order
from shopflow.engine import scan


class Fulfillment(unittest.TestCase):
    def setUp(self):
        self.state = sample()

    def run_scan(self, **kw):
        return scan(self.state, now=NOW, **kw)

    def by_id(self, **kw):
        return {r["order"]: r for r in self.run_scan(**kw)["items"]}

    def test_deadline_priority_and_read_only(self):
        before = deepcopy(self.state)
        rows = self.by_id(percent=50)
        self.assertEqual(rows["JD-231"]["kind"], "covered")
        self.assertEqual(rows["TM-301"]["shortage"], {"BAG": 3})
        self.assertEqual(rows["DY-143"]["shortage"], {"BAG": 1})
        self.assertEqual(self.state, before)
        self.state["orders"].reverse()
        self.assertEqual(rows, self.by_id(percent=50))

    def test_single_shop_and_bad_scope(self):
        rows = self.by_id(scope="tm", percent=50)
        self.assertEqual(set(rows), {"TM-301", "TM-302"})
        self.assertEqual(rows["TM-301"]["kind"], "covered")
        with self.assertRaises(ValueError):
            self.run_scan(scope="no-such-shop")

    def test_time_boundary_and_late(self):
        self.state["orders"][0]["deadline"] = (NOW + timedelta(hours=6)).isoformat()
        rows = self.by_id(hours=6)
        self.assertTrue(rows["TM-301"]["urgent"])
        self.assertTrue(rows["DY-142"]["late"])
        self.assertFalse(rows["JD-232"]["urgent"])
        self.assertNotIn("JD-233", rows)

    def test_partial_failure_never_consumes_other_items(self):
        first = order("A", "tm", 0, "BAG", 12)
        first["lines"].append({"sku": "CUP", "quantity": 41})
        self.state["orders"] = [first, order("B", "jd", 1, "BAG", 12)]
        rows = self.by_id()
        self.assertEqual(rows["A"]["shortage"], {"CUP": 1})
        self.assertEqual(rows["B"]["kind"], "covered")

    def test_existing_hold_and_partial_shipments(self):
        line = self.state["orders"][0]["lines"][0]
        line.update(quantity=6, shipped=1, cancelled=2, reserved=2)
        self.assertEqual(
            self.by_id(scope="tm", percent=10)["TM-301"]["kind"], "covered"
        )
        line.update(reserved=4)
        self.assertEqual(self.by_id()["TM-301"]["kind"], "verify")

    def test_duplicate_sku_lines(self):
        lines = self.state["orders"][0]["lines"]
        lines.append({"sku": "BAG", "quantity": 9})
        self.assertEqual(self.by_id(scope="tm")["TM-301"]["shortage"], {"BAG": 1})

    def test_inconsistent_inventory_or_duplicate_record(self):
        p = self.state["products"][0]
        for invalid in (-1, False, 3.5, "9"):
            p["stock"] = invalid
            self.assertEqual(self.by_id()["JD-231"]["kind"], "verify")
        p["stock"] = 16
        self.state["products"].append(p.copy())
        self.assertEqual(self.by_id()["JD-231"]["kind"], "verify")

    def test_available_cap(self):
        self.state["products"][0]["available"] = 2
        self.assertEqual(self.by_id()["JD-231"]["shortage"], {"BAG": 3})

    def test_uncertain_order_is_skipped(self):
        for bad in [
            {"syncConflict": True},
            {"status": "待审核"},
            {"lines": []},
            {"deadline": "2026-12-27T14:23:00"},
            {"lines": [None]},
            {"lines": [{"sku": "MISSING", "quantity": 1}]},
            {"paymentStatus": "待付款"},
        ]:
            self.state = sample()
            self.state["orders"][1].update(bad)
            rows = self.by_id(percent=50)
            self.assertEqual(rows["JD-231"]["kind"], "verify")
            self.assertEqual(rows["TM-301"]["kind"], "covered")

    def test_duplicate_order_and_closed_lines(self):
        self.state["orders"].append(self.state["orders"][1].copy())
        self.state["orders"][0]["lines"][0]["shipped"] = 4
        report = self.run_scan()
        self.assertEqual(report["summary"]["verify"], 3)
        self.assertNotIn("TM-301", self.by_id())

    def test_limit_applies_after_count(self):
        report = self.run_scan(limit=1)
        self.assertEqual(report["total"], 6)
        self.assertTrue(report["truncated"])
        self.assertEqual(len(report["items"]), 1)
        self.assertEqual(report["summary"], {"short": 0, "covered": 5, "verify": 1})

    def test_options(self):
        for invalid in ({"hours": 1}, {"limit": 0}, {"limit": True}, {"percent": 25}):
            with self.assertRaises(ValueError):
                self.run_scan(**invalid)
