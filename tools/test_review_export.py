"""Release checks for the hosted demonstration. Run alongside test_demo_container.py."""

import json
import re
import unittest

from export_review import DAYS, ROOT, SNAPSHOT, render


class ReviewExportTests(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "docs/index.html").read_text("utf-8")
        self.data = json.loads(re.search(r'id="review-data">(.*?)</script>', self.html).group(1))

    def test_render_matches_desk_and_public_fixture(self):
        self.assertEqual(self.data["snapshot"], SNAPSHOT)
        self.assertEqual(tuple(self.data["days"]), DAYS)
        self.assertEqual(render(self.data), self.html)
        self.assertTrue((ROOT / "docs/DATA-LICENSE.txt").is_file())

    def test_all_products_suppliers_and_orders(self):
        products = {p["id"] for p in self.data["products"]}
        self.assertEqual(len(products), 24)
        for day, total in zip(DAYS, (32, 138)):
            data = self.data["days"][day]
            self.assertEqual(set(data["lots"]), products)
            self.assertEqual(len(data["suppliers"]), 6)
            self.assertEqual(sum(len(orders) for orders in data["orders"].values()), total)
            for supplier in data["suppliers"]:
                key = supplier["supplierId"]
                self.assertEqual(len(data["orders"][key]), supplier["stillIncomplete"])
                self.assertIn(key, data["history"])

    def test_snapshot_and_projection_do_not_share_alerts(self):
        current, later = (self.data["days"][day] for day in DAYS)
        self.assertEqual(current["weather"]["currentRh"], 84)
        self.assertEqual(current["weather"]["issueStatus"], "open")
        self.assertEqual(later["weather"], {"mode": "replay", "status": "missing"})
        self.assertEqual(current["orders"]["SUP-0002"][0]["lines"][0]["short"], 300)
        self.assertEqual(current["lots"]["PART002"]["selected"]["availableQuantity"], 1560)

    def test_offline_reader_and_markup_escaping(self):
        self.assertNotIn("fetch(", self.html)
        self.assertNotIn("DeskCheck_", self.html)
        self.assertIn("default-src 'none'", self.html)
        self.assertNotIn('<script src=', self.html)
        self.data["products"][0]["name"] = "Pears </script> & cream"
        self.assertNotIn("Pears </script>", render(self.data))
