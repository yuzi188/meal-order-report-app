import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


TMP = tempfile.TemporaryDirectory()
os.environ["DATA_DIR"] = TMP.name
os.environ["TZ"] = "Asia/Bishkek"

import order_app_server as app


class BishkekTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.DATA_DIR = Path(TMP.name)
        app.DB_PATH = app.DATA_DIR / "meal_order_reports.sqlite3"
        app.init_db()

    def test_menu_and_lines(self):
        day = app.load_menu()[app.today_key()]
        categories = {item["category"] for meal in day["meals"] for item in meal["items"]}
        self.assertIn("清真餐", categories)
        self.assertIn("台灣餐", categories)
        self.assertEqual(app.CUISINES, ["halal", "taiwan"])
        self.assertEqual(app.DEPARTMENTS[0], "一廠")

    def test_next_day_lock_and_fallback(self):
        tomorrow = app.tomorrow_key()
        payload = {
            "date": tomorrow,
            "unit": "一廠",
            "entries": [
                {"meal_key": "lunch", "cuisine": "halal", "count": 8, "delivery_location": "食堂", "line_key": "lunch-halal"},
                {"meal_key": "lunch", "cuisine": "taiwan", "count": 3, "delivery_location": "食堂", "line_key": "lunch-taiwan"},
            ],
        }
        saved = app.save_report(payload)
        self.assertTrue(saved["ok"])
        with self.assertRaises(ValueError):
            app.save_report({**payload, "date": app.today_key()})
        summary = app.summary(tomorrow)
        self.assertEqual(summary["totals"]["lunch"]["halal"], 8)
        self.assertIn("二廠", summary["missing_units"])

    def test_halal_menu_block_and_cost(self):
        with self.assertRaises(ValueError):
            app.canteen_extra.ensure_halal_dish("清真餐", "滷肉飯")
        app.canteen_extra.ensure_halal_dish("台灣餐", "滷肉飯")
        row = app.save_cost({"date": app.today_key(), "pork_cost": 200, "cambodia_cost": 500, "vegetable_cost": 100})
        self.assertEqual(row["row"]["halal_cost"], 500)
        self.assertEqual(row["row"]["taiwan_food_cost"], 300)
        self.assertEqual(row["row"]["currency"], "KGS")

    def test_bot_parse(self):
        payload = app.parse_bot_3f_report("一廠\n午餐 清真 10 台灣 4")
        self.assertEqual(payload["unit"], "一廠")
        self.assertEqual(payload["date"], app.tomorrow_key())
        counts = {(e["meal_key"], e["cuisine"]): e["count"] for e in payload["entries"]}
        self.assertEqual(counts[("lunch", "halal")], 10)
        self.assertEqual(counts[("lunch", "taiwan")], 4)


if __name__ == "__main__":
    unittest.main()
