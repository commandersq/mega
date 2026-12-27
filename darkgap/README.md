# DarkGap — میزبانی کاملاً محلی روی گوشی

DarkGap با React/Vite، Node.js/Express، Socket.IO و PostgreSQL اجرا می‌شود. در این حالت، فرانت‌اند، بک‌اند، دیتابیس و فایل‌های آپلودشده روی همان گوشی هستند و سرور فقط روی `127.0.0.1` گوش می‌دهد؛ از دستگاه‌های دیگر شبکه قابل دسترسی نیست.

## نصب و اجرای اولیه در Termux

این مراحل فقط برای راه‌اندازی اولیه هستند:

```bash
pkg update
pkg install -y nodejs-lts postgresql unzip
initdb $PREFIX/var/lib/postgresql
pg_ctl -D $PREFIX/var/lib/postgresql start
createdb darkgap
cd ~/DarkGapLocal
npm install
npm start
```

سپس در مرورگر همان گوشی باز کن:

`http://127.0.0.1:3000`

در دفعات بعد، فقط PostgreSQL را در صورت خاموش بودن اجرا کن و سپس:

```bash
cd ~/DarkGapLocal
pg_ctl -D $PREFIX/var/lib/postgresql status || pg_ctl -D $PREFIX/var/lib/postgresql start
npm start
```

## اعلان‌ها

- اعلان داخل مرورگر وقتی صفحه در پس‌زمینه است، با اجازه‌ی اعلان مرورگر کار می‌کند.
- برای اعلان اندروید وقتی خود سایت بسته است، سرور محلی باید همچنان در Termux اجرا باشد.
- برای این حالت، اپ همراه **Termux:API** را از همان منبعی که Termux را نصب کرده‌ای نصب کن، سپس داخل Termux اجرا کن:

```bash
pkg install termux-api
termux-notification --title "DarkGap" --content "آزمایش اعلان"
```

اگر فرمان آزمایشی اعلان اندروید را نشان داد، اعلان پیام‌های جدید نیز از سمت سرور محلی فعال می‌شود. برای غیرفعال‌کردن اعلان‌های Termux هنگام اجرا:

```bash
DARKGAP_TERMUX_NOTIFICATIONS=0 npm start
```

**محدودیت مهم:** اگر Termux یا سرور متوقف شود، اعلان محلی هم اجرا نمی‌شود. اندروید ممکن است اجرای پس‌زمینه را محدود کند؛ مجوز اعلان و تنظیمات باتری Termux و Termux:API را بررسی کن. اعلان مرورگر به‌تنهایی تضمین‌کننده‌ی دریافت پیام پس از بسته‌شدن کامل سایت نیست.

## نگهداری داده‌ها

- دیتابیس PostgreSQL با نام `darkgap` و پوشه‌ی `uploads` داده‌های اصلی را نگه می‌دارند.
- اجرای برنامه به‌صورت خودکار جدول‌های لازم را ایجاد/به‌روزرسانی می‌کند.
- برای نصب مجدد یا به‌روزرسانی، دیتابیس را حذف نکن و `initdb` یا `createdb` را دوباره اجرا نکن.
- از دیتابیس و پوشه‌ی `uploads` نسخه‌ی پشتیبان جداگانه بگیر.

## تست

```bash
npm test
```
