# 比什凱克員工食堂

沿用原本的 Telegram 機器人、小程式回報與菜金後台，改為清真餐 / 台灣餐，並補上員工用餐頁與人事、出勤、備料、庫存、耗損、食安、請款。

## Run

```bash
python order_app_server.py
```

## URLs

- 廚房小程式：`/`
- 員工用餐：`/diner`
- 後台：`/admin`

## Admin Login

Default admin login:

- Username: `ofa5153`
- Password: `585858`

For production, set Railway variables:

- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `ADMIN_SESSION_SECRET`

Existing Telegram variables stay the same.

## Railway Persistence

The app stores reports in SQLite. Railway deploys use an ephemeral filesystem unless a Volume is mounted.

To keep statistics after redeploys:

- Add a Railway Volume.
- Mount it to a path such as `/data`.
- Set `DATA_DIR=/data`, or rely on Railway's `RAILWAY_VOLUME_MOUNT_PATH` when available.

## Logic kept from the original app

- Mini-app date picker, meal tabs, department counts, delivery table, feedback
- Telegram `/start`, 今日菜單, 送餐總表, 送餐總數, 人數回報, 每日菜金
- Daily cost: pork / vegetable / frozen count into Taiwanese food cost; the other line is entered separately
- Admin overview, monthly cost, daily input, 5-day totals, monthly total menu, fixed counts, storage

## Bishkek additions

- Timezone `Asia/Bishkek`, currency KGS, salaries USD
- Headcount is for the next day; the previous day stays open; the meal day is locked
- Unreported units fall back to their previous counts
- Dish photos are uploaded; AI image generation is off
