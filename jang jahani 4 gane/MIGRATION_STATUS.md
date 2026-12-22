# وضعیت انتقال World War → Peyk (dkrobot)

## مرجع (خواندنی)
- `commandersw/World-war-bale-bot`
- بدون هیچ تغییر روی مرجع

## مقصد
- `commandersq/dkrobot`

## حذف‌شده از مقصد (عمدی)
- Legendary
- فروشگاه پولی / wallet (`ng:pshop`)
- تداخل text_router با دکمه‌های NG (دیگر دوباره‌handle نمی‌شوند)

## هم‌راستا با مرجع
- متن و ترتیب منوی اصلی (menus_v4)
- hub بخش‌های بیشتر و زیرمنوها (mil/diplo/oil/industry/docs/info)
- callbackهای کلیدی `ng:*` (home/back/claim/shop/inv/more/…)
- هسته `modules/ng` + migrationهای افزایشی

## باقی‌مانده
- منطق کامل حمله/خرید سبد/پنل ادمین end-to-end
- برخی callbackهای عمیق ng_ui هنوز پیام «در حال اتصال» دارند
