import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Secrets are supplied through environment variables (Railway Variables or local .env).
BALE_BOT_TOKEN = os.getenv("BALE_BOT_TOKEN", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
RUBIKA_BOT_TOKEN = os.getenv("RUBIKA_BOT_TOKEN", "").strip()
SPLUS_BOT_TOKEN = os.getenv("SPLUS_BOT_TOKEN", "").strip()
MAIN_BOT_TOKEN = os.getenv("MAIN_BOT_TOKEN", "").strip()

# Preserve the current repository setting; replace with the real numeric owner ID if needed.
OWNER_ID = int(os.getenv("OWNER_ID", "123456789"))

BALE = os.getenv("BALE", "true").strip().lower() in {"1", "true", "yes", "on"}
TELEGRAM = os.getenv("TELEGRAM", "false").strip().lower() in {"1", "true", "yes", "on"}
RUBIKA = os.getenv("RUBIKA", "false").strip().lower() in {"1", "true", "yes", "on"}
SPLUS = os.getenv("SPLUS", "true").strip().lower() in {"1", "true", "yes", "on"}

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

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
        missing.append("OWNER_ID environment variable (numeric owner ID)")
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
