import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Main bot tokens are read from this private GitHub config.py file.
# DATABASE_URL and non-token runtime settings are supplied through Railway Variables.
BALE_BOT_TOKEN = "2104152946:aBL61f3K4unGSFNmF8AoV9YdpSMSwlaO0V4"  # مقدار توکن را پس از خصوصی‌کردن ریپو اینجا قرار بده
TELEGRAM_BOT_TOKEN = "9111752301:AAFEUC-cTTyqPSjKAJPVUCjjfQFQYx5tRgw"  # مقدار توکن را پس از خصوصی‌کردن ریپو اینجا قرار بده
RUBIKA_BOT_TOKEN = "DCHBIA0VDVWGLOKGZEHOHTIRICHSQELAOCRXNSTGUWWKILSXVQGHXJWMPGQYYMRU"  # مقدار توکن را پس از خصوصی‌کردن ریپو اینجا قرار بده
SPLUS_BOT_TOKEN = "71757659:3LJXIH8MlSLiswetGyZ4Rkw7EpVMBhuSbEU"  # مقدار توکن را پس از خصوصی‌کردن ریپو اینجا قرار بده
MAIN_BOT_TOKEN = ""  # مقدار توکن را پس از خصوصی‌کردن ریپو اینجا قرار بده
# Set the actual value in Railway > dkrobot > Variables (keep credentials out of GitHub).
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# User IDs are different on each messenger.
OWNER_IDS = {
    "bale": "1967315238",
    "splus": "30530137",
    "telegram": "7220599737",
    "rubika": "",
}
# Backward-compatible legacy setting.
OWNER_ID = int(OWNER_IDS["bale"] or "1967315238")

BALE = os.getenv("BALE", "true").strip().lower() in {"1", "true", "yes", "on"}
TELEGRAM = os.getenv("TELEGRAM", "true").strip().lower() in {"1", "true", "yes", "on"}
RUBIKA = os.getenv("RUBIKA", "false").strip().lower() in {"1", "true", "yes", "on"}
SPLUS = os.getenv("SPLUS", "true").strip().lower() in {"1", "true", "yes", "on"}

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Local SQLite is only a development fallback; Railway uses its Postgres reference.
if not DATABASE_URL:
    DATABASE_URL = f"sqlite+aiosqlite:///{(DATA_DIR / 'dkgap.db').as_posix()}"

ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY", "").strip()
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
    if not OWNER_IDS["bale"].isdigit() or int(OWNER_IDS["bale"]) <= 0:
        missing.append("BALE_OWNER_ID must be a positive numeric ID")
    if not ENCRYPTION_KEY:
        missing.append("ENCRYPTION_KEY environment variable")
    enabled = get_enabled_main_bots()
    if not enabled:
        missing.append("at least one main bot platform must be enabled")
    for platform, token, label in enabled:
        if not token:
            missing.append(f"main bot token for {label}")
    if missing:
        raise RuntimeError(
            "Incomplete configuration:\\n- " + "\\n- ".join(missing)
        )
