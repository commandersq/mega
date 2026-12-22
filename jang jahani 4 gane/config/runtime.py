"""Runtime configuration loader. Reads config.py without printing or changing secrets."""
from __future__ import annotations
import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def _local():
    path = ROOT / "config.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_ww_runtime_config", path)
    if not spec or not spec.loader:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def _value(local, names, default=None):
    for name in names:
        env = os.getenv(name)
        if env is not None and str(env).strip():
            return env
        if local is not None and hasattr(local, name):
            value = getattr(local, name)
            if value is not None and str(value).strip():
                return value
    return default

def _token_from_map(local, platform):
    if local is None:
        return None
    mapping = getattr(local, "BOT_TOKENS", None)
    if not isinstance(mapping, dict):
        return None
    aliases = {
        "bale": ("bale", "BALE", "bale_bot", "BALE_BOT"),
        "splus": ("splus", "SPLUS", "soroush", "SOROUSH", "soroush_plus"),
        "telegram": ("telegram", "TELEGRAM"),
        "rubika": ("rubika", "RUBIKA"),
    }
    for key in aliases.get(platform, (platform, platform.upper())):
        value = mapping.get(key)
        if value:
            return str(value).strip()
    return None

def _owner_id(local):
    raw = _value(local, ("OWNER_ID", "OWNER_IDS"), 0)
    if isinstance(raw, (list, tuple, set)):
        raw = next(iter(raw), 0)
    if isinstance(raw, str):
        raw = raw.replace(";", ",").split(",", 1)[0].strip()
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 0

def load_runtime_config():
    local = _local()
    platform = str(_value(local, ("PEYK_PLATFORM", "BOT_PLATFORM", "PLATFORM"), "bale")).strip().lower()
    if platform in ("soroush", "soroush_plus", "soroush-plus"):
        platform = "splus"
    if platform not in ("bale", "splus", "telegram", "rubika"):
        raise ValueError("PEYK_PLATFORM must be bale, splus, telegram, or rubika")

    token_names = {
        "bale": ("BALE_BOT_TOKEN", "BALE_TOKEN", "BOT_TOKEN"),
        "splus": ("SPLUS_BOT_TOKEN", "SOROUSH_BOT_TOKEN", "SPLUS_TOKEN", "BOT_TOKEN"),
        "telegram": ("TELEGRAM_BOT_TOKEN", "TELEGRAM_TOKEN", "BOT_TOKEN"),
        "rubika": ("RUBIKA_BOT_TOKEN", "RUBIKA_TOKEN", "BOT_TOKEN"),
    }
    token = _value(local, token_names[platform]) or _token_from_map(local, platform)
    database_url = _value(local, ("DATABASE_URL", "POSTGRES_URL"), "")
    if not token:
        raise ValueError(f"Bot token for platform {platform!r} is missing in config.py or environment.")
    if not database_url:
        raise ValueError("DATABASE_URL is missing in config.py or environment.")
    return {
        "platform": platform,
        "token": str(token).strip(),
        "database_url": str(database_url).strip(),
        "owner_id": _owner_id(local),
        "bot_name": str(_value(local, ("BOT_NAME",), "WORLD WAR") or "WORLD WAR"),
    }
