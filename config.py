import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# توکن ربات‌های مادر؛ توکن‌ها را فقط در همین فایل و به‌صورت خصوصی قرار دهید.
BALE_BOT_TOKEN = "856112327:M-4YNGqGar42I6f90cl_ek3_qTdRVa-FIy8"
TELEGRAM_BOT_TOKEN = ""
RUBIKA_BOT_TOKEN = "DCGFHD0CPCZTWJCHSKEPICVXYTONCFLLFZNBFLZRCQVHNYGCYJTCEQQXKFSGWSZB"
SPLUS_BOT_TOKEN = "71746589:2gEngabQLAk7ohkZSULlTlQfYtEoecjLUI4"

# سازگاری با نسخه قبلی: اگر BALE_BOT_TOKEN خالی باشد از این مقدار استفاده می‌شود.
MAIN_BOT_TOKEN = ""

# آیدی عددی مالک؛ فقط عدد و بدون کوتیشن.
OWNER_ID = 123456789

# روشن/خاموش کردن مستقل ربات مادر هر پلتفرم
BALE = True
TELEGRAM = False
RUBIKA = False
SPLUS = True

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# کلید رمزنگاری توکن ربات‌های کاربران از فایل .env خوانده می‌شود.
ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY", "").strip()
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite+aiosqlite:///{(DATA_DIR / 'dkgap.db').as_posix()}",
).strip()
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

MAX_BOTS_PER_USER = 10
MAX_ACTIVE_BOTS_PER_USER = 2
TARGET_CONCURRENT_BOTS = 100

PLATFORM_LABELS = {
    "bale": "بله",
    "telegram": "تلگرام",
    "rubika": "روبیکا",
    "splus": "سروش‌پلاس",
}


def get_enabled_main_bots():
    """Return enabled main-bot configurations as (platform, token, label)."""
    configured = (
        ("bale", BALE, BALE_BOT_TOKEN or MAIN_BOT_TOKEN),
        ("telegram", TELEGRAM, TELEGRAM_BOT_TOKEN),
        ("rubika", RUBIKA, RUBIKA_BOT_TOKEN),
        ("splus", SPLUS, SPLUS_BOT_TOKEN),
    )
    return [
        (platform, token.strip(), PLATFORM_LABELS[platform])
        for platform, enabled, token in configured
        if enabled
    ]


def validate_config():
    missing = []
    if not isinstance(OWNER_ID, int) or OWNER_ID <= 0:
        missing.append("OWNER_ID در config.py (آیدی عددی مالک)")
    if not ENCRYPTION_KEY:
        missing.append("ENCRYPTION_KEY در فایل .env")

    enabled = get_enabled_main_bots()
    if not enabled:
        missing.append(
            "حداقل یکی از سوییچ‌های BALE / TELEGRAM / RUBIKA / SPLUS باید True باشد"
        )
    for platform, token, label in enabled:
        if not token:
            missing.append(f"توکن ربات مادر {label} در config.py")

    if missing:
        raise RuntimeError(
            "تنظیمات ناقص است:\n- "
            + "\n- ".join(missing)
            + "\nابتدا موارد بالا را تکمیل کنید."
        )
