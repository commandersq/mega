# WORLD WAR — Peyk Edition

این شاخه، هستهٔ اجرایی اولیهٔ WORLD WAR را با Peyk راه‌اندازی می‌کند.

## وضعیت فعلی
- اجرای ربات با Peyk و انتخاب پیام‌رسان از تنظیمات
- فرمان‌های واقعی `/start`، `/help`، `/menu`، `/profile` و `/status`
- ثبت و به‌روزرسانی کاربران در PostgreSQL
- استفاده از جدول مستقل `ww_runtime_players`؛ داده‌ها و جدول‌های قدیمی بازی حذف یا بازنویسی نمی‌شوند.
- فایل‌های حساس `config.py` و `config_legacy.py` خارج از این انتقال باقی می‌مانند.

## تنظیمات موردنیاز
مقادیر زیر باید در `config.py` موجود باشند یا به‌صورت متغیر محیطی تعریف شوند:
- توکن پلتفرم انتخاب‌شده: `BALE_BOT_TOKEN` یا `SPLUS_BOT_TOKEN` (یا کلید متناظر در `BOT_TOKENS`)
- `DATABASE_URL`
- `OWNER_ID` یا `OWNER_IDS` (برای مراحل بعدی)

پلتفرم پیش‌فرض `bale` است. برای سروش‌پلاس مقدار `PEYK_PLATFORM=splus` تنظیم شود.

## اجرا
```bash
pip install -r requirements.txt
python main.py
```

Railway از `Procfile` و `railway.toml` استفاده می‌کند.
