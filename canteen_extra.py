"""Bishkek canteen extras that sit on top of the original report/cost app."""

import json
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path


LINE_KEYS = ["halal", "taiwan"]
LINE_LABELS = {"halal": "清真餐", "taiwan": "台灣餐"}
MEAL_KEYS = ["breakfast", "lunch", "dinner", "late_night"]
DEFAULT_MEALS = [
    {"key": "breakfast", "label": "早餐", "time": "07:30"},
    {"key": "lunch", "label": "午餐", "time": "12:00"},
    {"key": "dinner", "label": "晚餐", "time": "18:00"},
    {"key": "late_night", "label": "宵夜", "time": "22:00"},
]
NON_HALAL_KEYWORDS = [
    "豬肉", "豬油", "豬排", "豬腳", "豬肝", "豬肚", "培根", "火腿", "臘肉", "腊肉",
    "滷肉", "爌肉", "控肉", "豬", "米酒", "料理酒", "味醂", "mirin", "紹興", "花雕",
    "啤酒", "紅酒", "白酒", "酒精", "料酒", "pork", "lard", "bacon", "ham", "alcohol", "wine",
]
MONTH_DAY_MENUS = [
    {
        "halal": {"breakfast": ["牛肉蛋餅", "豆漿"], "lunch": ["羊肉抓飯", "蔬菜湯"], "dinner": ["烤雞腿", "番茄炒蛋"], "late_night": ["牛肉湯麵"]},
        "taiwan": {"breakfast": ["飯糰", "奶茶"], "lunch": ["滷肉飯", "燙青菜"], "dinner": ["三杯雞", "貢丸湯"], "late_night": ["牛肉麵"]},
    },
    {
        "halal": {"breakfast": ["雞肉粥", "奶茶"], "lunch": ["牛肉麵", "炒青菜"], "dinner": ["羊肉湯", "烤餅"], "late_night": ["雞肉湯麵"]},
        "taiwan": {"breakfast": ["蛋餅", "豆漿"], "lunch": ["雞腿飯", "燙青菜"], "dinner": ["宮保雞丁", "玉米湯"], "late_night": ["陽春麵"]},
    },
    {
        "halal": {"breakfast": ["牛肉湯餃", "紅茶"], "lunch": ["抓飯", "黃瓜沙拉"], "dinner": ["烤魚", "蔬菜湯"], "late_night": ["牛肉餛飩"]},
        "taiwan": {"breakfast": ["蘿蔔糕", "奶茶"], "lunch": ["滷雞腿飯", "炒高麗菜"], "dinner": ["糖醋雞", "紫菜湯"], "late_night": ["滷味拼盤"]},
    },
]

INGREDIENTS = {
    "羊肉抓飯": [{"name": "羊肉", "qty": 0.12, "unit": "kg"}, {"name": "米", "qty": 0.15, "unit": "kg"}],
    "滷肉飯": [{"name": "豬肉", "qty": 0.1, "unit": "kg"}, {"name": "米", "qty": 0.15, "unit": "kg"}],
    "烤雞腿": [{"name": "雞腿", "qty": 0.18, "unit": "kg"}],
    "三杯雞": [{"name": "雞肉", "qty": 0.15, "unit": "kg"}],
    "牛肉麵": [{"name": "牛肉", "qty": 0.12, "unit": "kg"}, {"name": "麵條", "qty": 0.12, "unit": "kg"}],
    "牛肉湯麵": [{"name": "牛肉", "qty": 0.08, "unit": "kg"}, {"name": "麵條", "qty": 0.12, "unit": "kg"}],
    "蔬菜湯": [{"name": "高麗菜", "qty": 0.08, "unit": "kg"}],
    "燙青菜": [{"name": "青菜", "qty": 0.12, "unit": "kg"}],
}


def find_non_halal(text):
    blob = str(text or "")
    hits = []
    for keyword in NON_HALAL_KEYWORDS:
        if keyword.lower() in blob.lower() and keyword not in hits:
            hits.append(keyword)
    return hits


def ensure_halal_dish(category, dish):
    if str(category or "") != "清真餐":
        return
    hits = find_non_halal(dish)
    if hits:
        raise ValueError("清真餐不可使用非清真食材：" + "、".join(hits))


def meals_config(get_setting):
    stored = get_setting("meals")
    if stored:
        try:
            meals = json.loads(stored)
            if isinstance(meals, list) and len(meals) == 4:
                return meals
        except Exception:
            pass
    return json.loads(json.dumps(DEFAULT_MEALS))


def generated_day(report_date, meals=None):
    day = datetime.strptime(report_date, "%Y-%m-%d")
    meals = meals or DEFAULT_MEALS
    template = MONTH_DAY_MENUS[(day.day - 1) % len(MONTH_DAY_MENUS)]
    result_meals = []
    for meal in meals:
        items = []
        for line_key in LINE_KEYS:
            for dish in template[line_key][meal["key"]]:
                items.append({"category": LINE_LABELS[line_key], "dish": dish, "line": line_key})
        result_meals.append({"key": meal["key"], "label": meal["label"], "time": meal["time"], "items": items})
    return {
        "date": report_date,
        "display_date": f"{day.month}/{day.day}",
        "meals": result_meals,
    }


def generated_menu(start_date, end_date, meals=None):
    start = datetime.strptime(start_date, "%Y-%m-%d").date()
    end = datetime.strptime(end_date, "%Y-%m-%d").date()
    menu = {}
    current = start
    while current <= end:
        key = current.isoformat()
        menu[key] = generated_day(key, meals)
        current += timedelta(days=1)
    return menu


def init_extra_tables(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS monthly_menu_days (
            report_date TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dish_photos (
            dish TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT '',
            photo_path TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (dish, category)
        );
        CREATE TABLE IF NOT EXISTS cost_receipts (
            report_date TEXT NOT NULL,
            line_key TEXT NOT NULL,
            photo_path TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (report_date, line_key)
        );
        CREATE TABLE IF NOT EXISTS staff (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            nationality TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT '',
            probation_end TEXT NOT NULL DEFAULT '',
            salary_usd REAL NOT NULL DEFAULT 400,
            salary_after_usd REAL NOT NULL DEFAULT 450,
            company_housing INTEGER NOT NULL DEFAULT 0,
            visa_expiry TEXT NOT NULL DEFAULT '',
            work_permit_expiry TEXT NOT NULL DEFAULT '',
            health_cert_expiry TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS shifts (
            staff_id INTEGER PRIMARY KEY,
            start_time TEXT NOT NULL DEFAULT '10:00',
            end_time TEXT NOT NULL DEFAULT '22:00',
            break_hours REAL NOT NULL DEFAULT 2
        );
        CREATE TABLE IF NOT EXISTS attendance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER NOT NULL,
            work_date TEXT NOT NULL,
            clock_in TEXT NOT NULL DEFAULT '',
            clock_out TEXT NOT NULL DEFAULT '',
            leave_type TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            UNIQUE (staff_id, work_date)
        );
        CREATE TABLE IF NOT EXISTS inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            qty REAL NOT NULL DEFAULT 0,
            unit TEXT NOT NULL DEFAULT 'kg',
            line_key TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS waste_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_date TEXT NOT NULL,
            item TEXT NOT NULL,
            qty REAL NOT NULL DEFAULT 0,
            unit TEXT NOT NULL DEFAULT 'kg',
            reason TEXT NOT NULL DEFAULT '',
            line_key TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS food_safety_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_date TEXT NOT NULL,
            check_item TEXT NOT NULL,
            result TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )


def save_upload(upload_dir, file_bytes, content_type, prefix):
    if len(file_bytes) > 8 * 1024 * 1024:
        raise ValueError("檔案太大")
    suffix = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}.get(content_type)
    if not suffix:
        raise ValueError("只接受 JPG / PNG / WEBP / GIF 照片")
    Path(upload_dir).mkdir(parents=True, exist_ok=True)
    path = Path(upload_dir) / f"{prefix}-{uuid.uuid4().hex}{suffix}"
    path.write_bytes(file_bytes)
    return str(path)


def staff_pay(row, today):
    salary = float(row.get("salary_usd") or 0)
    after = float(row.get("salary_after_usd") or salary)
    probation_end = str(row.get("probation_end") or "")
    on_probation = bool(probation_end and today <= probation_end)
    if probation_end and today > probation_end:
        salary = after
    housing = 0 if int(row.get("company_housing") or 0) else 50
    return {"salary_usd": salary, "housing_allowance_usd": housing, "total_usd": salary + housing, "on_probation": on_probation}


def expiry_alerts(staff_rows, today, days=30):
    alerts = []
    fields = [("visa_expiry", "簽證"), ("work_permit_expiry", "工作許可"), ("health_cert_expiry", "健康證")]
    today_date = datetime.strptime(today, "%Y-%m-%d").date()
    for staff in staff_rows:
        for field, label in fields:
            value = str(staff.get(field) or "")
            if not value:
                continue
            try:
                expiry = datetime.strptime(value, "%Y-%m-%d").date()
            except ValueError:
                continue
            remaining = (expiry - today_date).days
            if remaining <= days:
                alerts.append({"name": staff["name"], "document": label, "expiry": value, "days_left": remaining, "expired": remaining < 0})
    alerts.sort(key=lambda item: item["days_left"])
    return alerts


def parse_hhmm(value):
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    hour, minute = text.split(":")[:2]
    return int(hour) * 60 + int(minute)


def attendance_hours(row, shift):
    if row.get("leave_type"):
        return 0.0
    start = parse_hhmm(row.get("clock_in"))
    end = parse_hhmm(row.get("clock_out"))
    if start is None or end is None:
        return 0.0
    worked = end - start
    if worked < 0:
        worked += 24 * 60
    return round(max(0, worked / 60 - float((shift or {}).get("break_hours") or 0)), 2)


def prep_list(menu_day, summary):
    totals = summary.get("totals") or {}
    purchase = {}
    dishes = []
    for meal in (menu_day or {}).get("meals") or []:
        meal_totals = totals.get(meal["key"]) or {}
        for item in meal.get("items") or []:
            dish = str(item.get("dish") or "").strip()
            if not dish:
                continue
            line = item.get("line") or ("halal" if item.get("category") == "清真餐" else "taiwan")
            servings = int(meal_totals.get(line) or 0)
            dishes.append({"meal": meal["key"], "line": line, "dish": dish, "servings": servings})
            for ingredient in INGREDIENTS.get(dish, [{"name": dish, "qty": 0.1, "unit": "份"}]):
                key = (ingredient["name"], ingredient.get("unit") or "", line)
                purchase[key] = purchase.get(key, 0) + float(ingredient.get("qty") or 0) * servings
    return {
        "dishes": dishes,
        "purchase": [
            {"name": name, "unit": unit, "line_key": line, "qty": round(qty, 3)}
            for (name, unit, line), qty in sorted(purchase.items())
        ],
    }


def billing_rows(clients, summaries, prices):
    invoices = {
        unit: {"client": unit, "halal_meals": 0, "taiwan_meals": 0, "halal_amount": 0.0, "taiwan_amount": 0.0}
        for unit in clients
    }
    for summary in summaries:
        for unit, locations in (summary.get("units") or {}).items():
            if unit not in invoices:
                continue
            for meal in MEAL_KEYS:
                halal = 0
                taiwan = 0
                for location_rows in locations.values():
                    row = location_rows.get(meal) or {}
                    halal += int(row.get("halal") or row.get("cambodia") or 0)
                    taiwan += int(row.get("taiwan") or 0) + int(row.get("healthy") or 0)
                invoices[unit]["halal_meals"] += halal
                invoices[unit]["taiwan_meals"] += taiwan
                invoices[unit]["halal_amount"] += halal * float((prices.get("halal") or {}).get(meal) or 0)
                invoices[unit]["taiwan_amount"] += taiwan * float((prices.get("taiwan") or {}).get(meal) or 0)
    rows = []
    for item in invoices.values():
        item["halal_amount"] = round(item["halal_amount"], 2)
        item["taiwan_amount"] = round(item["taiwan_amount"], 2)
        item["total_amount"] = round(item["halal_amount"] + item["taiwan_amount"], 2)
        rows.append(item)
    return rows
