import json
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
                {"meal_key": "lunch", "cuisine": "halal", "count": 8, "delivery_location": "2F清真餐", "line_key": "lunch-halal"},
                {"meal_key": "lunch", "cuisine": "taiwan", "count": 3, "delivery_location": "2F台灣餐", "line_key": "lunch-taiwan"},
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

    def test_monthly_menu(self):
        month = app.today_key()[:7]
        data = app.month_menu(month)
        start, end = app.month_bounds(month)
        self.assertEqual(len(data["days"]), (end - start).days + 1)
        first = data["days"][0]
        second = data["days"][1]
        self.assertNotEqual(
            [item["dish"] for item in first["meals"][1]["items"]],
            [item["dish"] for item in second["meals"][1]["items"]],
        )
        target = data["days"][2]["date"]
        other = data["days"][3]["date"]
        original_other = [item["dish"] for item in app.month_menu(month)["days"][3]["meals"][1]["items"]]
        app.save_menu_updates({
            "month": month,
            "updates": [{"date": target, "meal_key": "lunch", "item_index": 0, "dish": "烤羊肉"}],
        })
        updated = app.month_menu(month)
        day = next(item for item in updated["days"] if item["date"] == target)
        other_day = next(item for item in updated["days"] if item["date"] == other)
        self.assertEqual(day["meals"][1]["items"][0]["dish"], "烤羊肉")
        self.assertEqual([item["dish"] for item in other_day["meals"][1]["items"]], original_other)

    def test_receipt_ai_parse_and_vendor_totals(self):
        parsed = app.canteen_extra.parse_receipt_json(
            '{"currency":"KGS","total":350,"vendor_name":"青菜行","items":[{"name_original":"картофель","name_zh":"馬鈴薯","qty":10,"unit":"kg","unit_price":20,"amount":200},{"name_original":"лук","name_zh":"洋蔥","qty":5,"unit":"kg","unit_price":30,"amount":150}]}'
        )
        self.assertEqual(parsed["total"], 350)
        self.assertEqual(len(parsed["items"]), 2)
        self.assertEqual(parsed["items"][0]["name_zh"], "馬鈴薯")
        self.assertEqual(parsed["items"][0]["original_name"], "картофель")
        totals = app.canteen_extra.vendor_cost_totals(
            [
                {"vendor_key": "pork", "line_key": "taiwan", "amount": 400},
                {"vendor_key": "halal_vegetable", "line_key": "halal", "amount": 120},
                {"vendor_key": "halal_frozen", "line_key": "halal", "amount": 80},
                {"vendor_key": "taiwan_vegetable", "line_key": "taiwan", "amount": 80},
                {"vendor_key": "rice", "line_key": "shared", "amount": 999},
                {"vendor_key": "seasoning", "line_key": "shared", "amount": 50},
                {"vendor_key": "gas", "line_key": "shared", "amount": 70},
            ],
            app.canteen_extra.DEFAULT_VENDORS,
        )
        self.assertEqual(totals["pork_cost"], 400)
        self.assertEqual(totals["taiwan_food"], 480)
        self.assertEqual(totals["halal_food"], 200)
        self.assertEqual(totals["rice_cost"], 999)
        self.assertEqual(totals["grocery_cost"], 50)
        self.assertEqual(totals["gas_cost"], 70)
        self.assertEqual([vendor["name"] for vendor in app.canteen_extra.DEFAULT_VENDORS], ["青菜商", "冷凍貨商", "豬肉商", "青菜商", "冷凍商", "調味品商", "米商", "瓦斯"])

    def test_vendor_amount_requires_receipt_then_can_correct(self):
        with self.assertRaises(ValueError):
            app.update_vendor_amount(app.today_key(), "taiwan", "pork", 123)
        app.init_db()
        with app.extra_db() as conn:
            conn.execute(
                """
                INSERT INTO vendor_receipts (
                    report_date, line_key, vendor_key, vendor_name, amount, currency, receipt_path, ai_raw, items_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'KGS', 'receipt.jpg', '{}', '[]', 'now')
                """,
                (app.today_key(), "taiwan", "pork", "豬肉商", 400),
            )
        result = app.update_vendor_amount(app.today_key(), "taiwan", "pork", 455.5)
        pork = next(vendor for vendor in result["vendors"] if vendor["key"] == "pork")
        self.assertEqual(pork["amount"], 455.5)
        self.assertEqual(result["totals"]["pork_cost"], 455.5)

    def test_inventory_follows_receipt_items(self):
        app.init_db()
        with app.extra_db() as conn:
            conn.execute("DELETE FROM price_records")
            conn.execute(
                """
                INSERT INTO price_records (
                    report_date, line_key, vendor_key, vendor_name, item_name, original_name, name_zh, qty, unit, unit_price, amount, created_at
                ) VALUES (?, 'halal', 'halal_vegetable', '青菜商', '馬鈴薯', 'картофель', '馬鈴薯', 10, 'kg', 20, 200, 'now')
                """,
                (app.today_key(),),
            )
            conn.execute(
                """
                INSERT INTO price_records (
                    report_date, line_key, vendor_key, vendor_name, item_name, original_name, name_zh, qty, unit, unit_price, amount, created_at
                ) VALUES (?, 'halal', 'halal_vegetable', '青菜商', '馬鈴薯', 'картофель', '馬鈴薯', 5, 'kg', 22, 110, 'now')
                """,
                (app.today_key(),),
            )
        data = app.extra_admin_get("/api/admin/inventory", {})
        potato = next(item for item in data["items"] if item["name_zh"] == "馬鈴薯")
        self.assertEqual(potato["qty"], 15)
        self.assertEqual(potato["last_price"], 22)
        self.assertEqual(potato["source"], "receipt")

    def test_seasoning_count_updates_remaining(self):
        app.init_db()
        with app.extra_db() as conn:
            conn.execute(
                """
                INSERT INTO price_records (
                    report_date, line_key, vendor_key, vendor_name, item_name, original_name, name_zh, qty, unit, unit_price, amount, created_at
                ) VALUES (?, 'shared', 'seasoning', '調味品商', '醬油', 'соевый соус', '醬油', 6, '瓶', 80, 480, 'now')
                """,
                (app.today_key(),),
            )
        stock = app.save_seasoning_count({"item_name": "醬油", "remaining_qty": 2, "status": "快沒了", "unit": "瓶"})
        item = next(row for row in stock["items"] if row["name"] == "醬油")
        self.assertEqual(item["inbound_qty"], 6)
        self.assertEqual(item["remaining_qty"], 2)
        self.assertEqual(item["status"], "快沒了")

    def test_fixed_reports_start_cleared(self):
        app.set_setting(
            "fixed_reports",
            json.dumps([{"unit": "1001", "location": "部門現場", "cuisine": "taiwan", "counts": {"lunch": 40}}], ensure_ascii=False),
        )
        app.set_setting("fixed_reports_reset_v1", "")
        with app.extra_db() as conn:
            conn.execute("DELETE FROM app_settings WHERE key = 'fixed_reports_reset_v1'")
        app.init_db()
        reports = app.fixed_reports_config()
        self.assertTrue(reports)
        self.assertTrue(all(not rule.get("counts") for rule in reports))
        self.assertEqual({rule["unit"] for rule in reports}, set(app.FIXED_REPORT_UNITS))

    def test_bot_parse(self):
        payload = app.parse_bot_3f_report("一廠\n午餐 清真 10 台灣 4")
        self.assertEqual(payload["unit"], "一廠")
        self.assertEqual(payload["date"], app.tomorrow_key())
        counts = {(e["meal_key"], e["cuisine"]): e["count"] for e in payload["entries"]}
        self.assertEqual(counts[("lunch", "halal")], 10)
        self.assertEqual(counts[("lunch", "taiwan")], 4)

    def test_delivery_locations_and_staff_portal(self):
        self.assertEqual(app.DELIVERY_LOCATIONS, ["2F台灣餐", "2F清真餐", "宿舍便當"])
        with self.assertRaises(ValueError):
            app.save_report({
                "date": app.tomorrow_key(),
                "unit": "一廠",
                "entries": [{"meal_key": "lunch", "cuisine": "taiwan", "count": 2, "delivery_location": "2F清真餐"}],
            })
        created = app.extra_admin_post("/api/admin/hr", {"name": "測試員工", "role": "廚工"})
        account = created["new_account"]
        self.assertTrue(account["username"])
        self.assertTrue(account["password"])
        staff = app.login_staff(account["username"], account["password"])
        token = app.clock_qr_token()
        with self.assertRaises(ValueError):
            app.staff_clock(staff["staff_id"], "bad-token", "in")
        home = app.staff_clock(staff["staff_id"], token, "in")
        self.assertTrue(home["attendance"]["clock_in"])
        home = app.save_leave_request(staff["staff_id"], {"start_date": app.today_key(), "end_date": app.today_key(), "leave_type": "休假"})
        self.assertEqual(home["leaves"][0]["status"], "pending")
        home = app.save_advance_request(staff["staff_id"], {"amount_usd": 20, "reason": "家用"})
        self.assertEqual(home["advances"][0]["amount_usd"], 20)
        areas = app.extra_admin_get("/api/admin/cleaning", {})
        self.assertGreaterEqual(len(areas["areas"]), 6)
        self.assertIsNone(app.extra_admin_get("/api/admin/billing", {}))


if __name__ == "__main__":
    unittest.main()
