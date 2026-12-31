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
        CREATE TABLE IF NOT EXISTS vendor_receipts (
            report_date TEXT NOT NULL,
            line_key TEXT NOT NULL,
            vendor_key TEXT NOT NULL,
            vendor_name TEXT NOT NULL,
            amount REAL NOT NULL DEFAULT 0,
            currency TEXT NOT NULL DEFAULT 'KGS',
            receipt_path TEXT NOT NULL DEFAULT '',
            ai_raw TEXT NOT NULL DEFAULT '',
            items_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (report_date, line_key, vendor_key)
        );
        CREATE TABLE IF NOT EXISTS price_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_date TEXT NOT NULL,
            line_key TEXT NOT NULL,
            vendor_key TEXT NOT NULL,
            vendor_name TEXT NOT NULL,
            item_name TEXT NOT NULL,
            original_name TEXT NOT NULL DEFAULT '',
            name_zh TEXT NOT NULL DEFAULT '',
            qty REAL NOT NULL DEFAULT 0,
            unit TEXT NOT NULL DEFAULT '',
            unit_price REAL NOT NULL DEFAULT 0,
            amount REAL NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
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
        CREATE TABLE IF NOT EXISTS staff_accounts (
            staff_id INTEGER PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS roster (
            staff_id INTEGER NOT NULL,
            work_date TEXT NOT NULL,
            shift_start TEXT NOT NULL DEFAULT '10:00',
            shift_end TEXT NOT NULL DEFAULT '22:00',
            leave_type TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (staff_id, work_date)
        );
        CREATE TABLE IF NOT EXISTS leave_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            leave_type TEXT NOT NULL DEFAULT '休假',
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS advance_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER NOT NULL,
            amount_usd REAL NOT NULL DEFAULT 0,
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS cleaning_areas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS cleaning_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            week_start TEXT NOT NULL,
            area_id INTEGER NOT NULL,
            staff_id INTEGER NOT NULL,
            photo_path TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            UNIQUE (week_start, area_id)
        );
        CREATE TABLE IF NOT EXISTS seasoning_counts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_date TEXT NOT NULL,
            item_name TEXT NOT NULL,
            remaining_qty REAL NOT NULL DEFAULT 0,
            unit TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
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


DEFAULT_VENDORS = [
    {"key": "halal_vegetable", "name": "青菜商", "line_key": "halal", "cost_group": "food"},
    {"key": "halal_frozen", "name": "冷凍貨商", "line_key": "halal", "cost_group": "food"},
    {"key": "pork", "name": "豬肉商", "line_key": "taiwan", "cost_group": "food"},
    {"key": "taiwan_vegetable", "name": "青菜商", "line_key": "taiwan", "cost_group": "food"},
    {"key": "taiwan_frozen", "name": "冷凍商", "line_key": "taiwan", "cost_group": "food"},
    {"key": "seasoning", "name": "調味品商", "line_key": "shared", "cost_group": "other"},
    {"key": "rice", "name": "米商", "line_key": "shared", "cost_group": "other"},
    {"key": "gas", "name": "瓦斯", "line_key": "shared", "cost_group": "other"},
]
DAILY_COST_VENDOR_KEYS = {
    vendor["key"] for vendor in DEFAULT_VENDORS if vendor["cost_group"] == "food"
}


def vendors_config(get_setting):
    return json.loads(json.dumps(DEFAULT_VENDORS))


def parse_receipt_json(text):
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        raw = raw.split("\n", 1)[-1]
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("AI 沒有讀到收據金額")
    data = json.loads(raw[start : end + 1])
    total = float(data.get("total") or 0)
    items = []
    for item in data.get("items") or []:
        original = str(item.get("name_original") or item.get("original_name") or item.get("name") or "").strip()
        name_zh = str(item.get("name_zh") or item.get("name_chinese") or "").strip()
        name = name_zh or original
        if not name:
            continue
        qty = float(item.get("qty") or 0)
        unit_price = float(item.get("unit_price") or 0)
        amount = float(item.get("amount") or 0)
        if not amount and qty and unit_price:
            amount = qty * unit_price
        items.append(
            {
                "name": name,
                "name_zh": name_zh or name,
                "original_name": original or name,
                "qty": qty,
                "unit": str(item.get("unit") or ""),
                "unit_price": unit_price,
                "amount": round(amount, 2),
            }
        )
    if total <= 0 and items:
        total = sum(item["amount"] for item in items)
    if total <= 0:
        raise ValueError("AI 沒有判斷出收據總額")
    return {
        "currency": str(data.get("currency") or "KGS"),
        "total": round(total, 2),
        "vendor_name": str(data.get("vendor_name") or ""),
        "items": items,
    }


def read_receipt_with_ai(image_bytes, content_type, api_key, model="gpt-4o-mini"):
    import base64
    import urllib.request

    if not api_key:
        raise ValueError("尚未設定 OPENAI_API_KEY，無法用 AI 判斷收據金額")
    mime = content_type if content_type in {"image/jpeg", "image/png", "image/webp", "image/gif"} else "image/jpeg"
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "請讀這張收據，只回 JSON，不要其他文字。"
                            "格式：{\"currency\":\"KGS\",\"total\":0,\"vendor_name\":\"\","
                            "\"items\":[{\"name_original\":\"\",\"name_zh\":\"\",\"qty\":0,\"unit\":\"\",\"unit_price\":0,\"amount\":0}]}。"
                            "total 是收據總額。看得到的品項都要列出單價與金額。幣別若是索姆就填 KGS。"
                            "name_original 保留收據原文，可能是俄文或吉爾吉斯文。"
                            "name_zh 必須翻成繁體中文，方便廚房人員知道叫了什麼。"
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"},
                    },
                ],
            }
        ],
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        body = json.loads(response.read().decode("utf-8"))
    text = (((body.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
    return parse_receipt_json(text)


def vendor_cost_totals(receipts, vendors):
    by_key = {vendor["key"]: vendor for vendor in vendors}
    totals = {
        "halal_food": 0.0,
        "taiwan_food": 0.0,
        "pork_cost": 0.0,
        "vegetable_cost": 0.0,
        "frozen_cost": 0.0,
        "grocery_cost": 0.0,
        "rice_cost": 0.0,
        "gas_cost": 0.0,
        "water_cost": 0.0,
    }
    for receipt in receipts:
        vendor = by_key.get(receipt["vendor_key"]) or {}
        amount = float(receipt.get("amount") or 0)
        line = vendor.get("line_key") or receipt.get("line_key")
        group = vendor.get("cost_group") or "food"
        key = vendor.get("key") or receipt.get("vendor_key")
        if key == "pork":
            totals["pork_cost"] += amount
        elif key == "taiwan_vegetable":
            totals["vegetable_cost"] += amount
        elif key == "taiwan_frozen":
            totals["frozen_cost"] += amount
        elif key == "seasoning":
            totals["grocery_cost"] += amount
        elif key == "rice":
            totals["rice_cost"] += amount
        elif key == "gas":
            totals["gas_cost"] += amount
        if key in DAILY_COST_VENDOR_KEYS and line == "halal":
            totals["halal_food"] += amount
        if key in DAILY_COST_VENDOR_KEYS and line == "taiwan":
            totals["taiwan_food"] += amount
    return {key: round(value, 2) for key, value in totals.items()}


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
