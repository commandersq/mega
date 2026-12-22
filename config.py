"""MEGA BOT configuration.

Secrets and deployment-specific settings are read from environment variables.
Existing fallback values are retained for local compatibility.
"""
import os
from dotenv import load_dotenv

load_dotenv()


def env_value(*names: str, default: str = "") -> str:
    """Return the first non-empty environment variable."""
    for name in names:
        value = os.getenv(name)
        if value and value.strip():
            return value.strip()
    return default


BOT_TOKEN = env_value("BOT_TOKEN", "BALE_BOT_TOKEN", default="2138298271:2iMV-ZM56hqeijSBiMJi6voWozUVWeQFfQA")
DATABASE_URL = env_value(
    "DATABASE_URL",
    "POSTGRES_URL",
    default="postgresql://postgres:xYkuvEwLnGL FZSymnqCRGWpkWPlpsPfG@postgres.railway.internal:5432/railway",
)
OWNER_ID = int(env_value("OWNER_ID", "BALE_OWNER_ID", default="1967315238"))
BOT_VERSION = env_value("BOT_VERSION", default="5.0.0 Beta")
POLL_TIMEOUT = int(env_value("POLL_TIMEOUT", default="25"))
LOG_LEVEL = env_value("LOG_LEVEL", default="INFO")
SUPPORT_TEXT = env_value("SUPPORT_TEXT", default="پشتیبانی: @Darkknight_support")
DONATION_TEXT = env_value(
    "DONATION_TEXT",
    default="برای حمایت مالی از توسعه MEGA BOT با مالک ربات هماهنگ کنید.",
)
