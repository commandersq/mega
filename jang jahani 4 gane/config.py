"""Central configuration for War World multi-platform bot."""

# ── Owners ──────────────────────────────────────────────────────────────
OWNER_IDS = {
    "bale": "1967315238",
    "telegram": "7220599737",
    "splus": "30530137",
    "rubika": "",  # Fill in the Rubika owner ID.
}

# Backward-compatible owner aliases.
OWNER_ID = int(OWNER_IDS["bale"])

# ── Bot tokens ──────────────────────────────────────────────────────────
# Fill these values manually. Do not add spaces around the tokens.
BOT_TOKENS = {
    "bale": "1662877163:dnx0s4hjXD6TTxESxSp5eZfT_lU2mABi6bg",
    "telegram": "9172018783:AAF5G4CzHBv8NwZaKO4kl1MxNZ-JjGcFiBI",
    "rubika": "DCHCHE0GAETRZXOUZCTIIAGSHWBTJYNPSMFRQNGITDXBRJDICMBJZAFDVNNWONRK",
    "splus": "71759635:BLv4CdBitPlh4Ax7IVYM3S8m_kratKqAZ_Y",
}

# Backward-compatible token names.
BALE_BOT_TOKEN = BOT_TOKENS["bale"]
TELEGRAM_BOT_TOKEN = BOT_TOKENS["telegram"]
RUBIKA_BOT_TOKEN = BOT_TOKENS["rubika"]
SPLUS_BOT_TOKEN = BOT_TOKENS["splus"]
MAIN_BOT_TOKEN = BALE_BOT_TOKEN

# ── Database ────────────────────────────────────────────────────────────
# Paste the full PostgreSQL connection URL here.
DATABASE_URL = "postgresql://postgres:phJuhaHKOzTCCmQioVFvCNSwIRXyBjne@postgres.railway.internal:5432/railway"

# ── Platform switches ──────────────────────────────────────────────────
BALE = False
TELEGRAM = True
RUBIKA = True
SPLUS = True

# ── Other settings ──────────────────────────────────────────────────────
ENCRYPTION_KEY = ""
LOG_LEVEL = "INFO"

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
        ("bale", BALE, BALE_BOT_TOKEN),
        ("telegram", TELEGRAM, TELEGRAM_BOT_TOKEN),
        ("rubika", RUBIKA, RUBIKA_BOT_TOKEN),
        ("splus", SPLUS, SPLUS_BOT_TOKEN),
    )
    return [
        (platform, token.strip(), PLATFORM_LABELS[platform])
        for platform, enabled, token in configured
        if enabled and token.strip()
    ]


def validate_config():
    missing = []
    for platform, owner_id in OWNER_IDS.items():
        if platform != "rubika" and (not owner_id.isdigit() or int(owner_id) <= 0):
            missing.append(f"valid owner ID for {platform}")
    if not DATABASE_URL.strip():
        missing.append("DATABASE_URL")
    if not ENCRYPTION_KEY.strip():
        missing.append("ENCRYPTION_KEY")
    for platform, enabled in (
        ("bale", BALE),
        ("telegram", TELEGRAM),
        ("rubika", RUBIKA),
        ("splus", SPLUS),
    ):
        if enabled and not BOT_TOKENS[platform].strip():
            missing.append(f"bot token for {platform}")
    if missing:
        raise RuntimeError("Incomplete configuration:\\n- " + "\\n- ".join(missing))
