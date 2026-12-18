# WORLD WAR — Peyk Edition

هستهٔ اجرایی WORLD WAR با کتابخانهٔ Peyk و یک پایگاه‌دادهٔ PostgreSQL مشترک.

## اجرای چندپلتفرمی
این سرویس چهار ربات مستقل را در یک فرایند اجرا می‌کند:
- Bale
- Soroush Plus
- Rubika
- Telegram

برای شروع سرویس، توکن هر چهار پلتفرم و مقدار `DATABASE_URL` باید در تنظیمات موجود باشند. نام‌های پشتیبانی‌شدهٔ توکن:
- Bale: `BALE_BOT_TOKEN` یا `BALE_TOKEN` یا `BALE`
- Soroush Plus: `SPLUS_BOT_TOKEN` یا `SOROUSH_BOT_TOKEN` یا `SPLUS_TOKEN` یا `SPLUS`
- Rubika: `RUBIKA_BOT_TOKEN` یا `RUBIKA_TOKEN` یا `RUBIKA`
- Telegram: `TELEGRAM_BOT_TOKEN` یا `TELEGRAM_TOKEN` یا `TELEGRAM`

همچنین می‌توان توکن‌ها را در دیکشنری `BOT_TOKENS` در تنظیمات قرار داد. مقدارهای محرمانه نباید در README یا مخزن ثبت شوند.

## داده‌ها
- ثبت بازیکن در جدول مستقل `ww_runtime_players` با کلید پلتفرم و شناسهٔ کاربر انجام می‌شود.
- جدول‌های قدیمی بازی پاک یا بازنویسی نمی‌شوند.
- این مرحله دیتابیس را reset یا migrate نمی‌کند.

## وضعیت قابلیت‌ها
در این مرحله فقط هستهٔ اجرایی و فرمان‌های پایهٔ موجود در `main.py` فعال‌اند. انتقال بخش‌های مجاز بازی مرحله‌ای انجام می‌شود؛ بخش‌های محدود فقط می‌توانند به‌صورت غیرفعال با پیام محدودیت نمایش داده شوند.

## اجرا
```bash
pip install -r requirements.txt
python main.py
```

Railway از `Procfile` و `railway.toml` استفاده می‌کند.
