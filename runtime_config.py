"""Runtime configuration loader for the four Peyk platforms.
Reads config.py at application runtime; never prints or changes secret values.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLATFORMS = ("bale", "splus", "rubika", "telegram")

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
    mapping = getattr(local, "BOT_TOKENS", None) if local is not None else None
    if not isinstance(mapping, dict):
        return None
    aliases = {
        "bale": ("bale", "BALE", "bale_bot", "BALE_BOT"),
        "splus": ("splus", "SPLUS", "soroush", "SOROUSH", "soroush_plus"),
        "rubika": ("rubika", "RUBIKA"),
        "telegram": ("telegram", "TELEGRAM"),
    }
    for key in aliases[platform]:
        value = mapping.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None

def _token(local, platform):
    names = {
        "bale": ("BALE_BOT_TOKEN", "BALE_TOKEN", "BALE"),
        "splus": ("SPLUS_BOT_TOKEN", "SOROUSH_BOT_TOKEN", "SPLUS_TOKEN", "SPLUS"),
        "rubika": ("RUBIKA_BOT_TOKEN", "RUBIKA_TOKEN", "RUBIKA"),
        "telegram": ("TELEGRAM_BOT_TOKEN", "TELEGRAM_TOKEN", "TELEGRAM"),
    }
    return _value(local, names[platform]) or _token_from_map(local, platform)

def _owner_id(local, platform):
    names = {
        "bale": ("BALE_OWNER_ID", "OWNER_ID", "OWNER_IDS"),
        "splus": ("SPLUS_OWNER_ID", "SOROUSH_OWNER_ID", "OWNER_ID", "OWNER_IDS"),
        "rubika": ("RUBIKA_OWNER_ID", "OWNER_ID", "OWNER_IDS"),
        "telegram": ("TELEGRAM_OWNER_ID", "OWNER_ID", "OWNER_IDS"),
    }
    raw = _value(local, names[platform], 0)
    if isinstance(raw, (list, tuple, set)):
        raw = next(iter(raw), 0)
    if isinstance(raw, str):
        raw = raw.replace(";", ",").split(",", 1)[0].strip()
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 0

def load_runtime_configs():
    local = _local()
    database_url = _value(local, ("DATABASE_URL", "POSTGRES_URL"), "")
    if not database_url:
        raise ValueError("DATABASE_URL is missing in config.py or environment.")

    configs = {}
    missing = []
    bot_name = str(_value(local, ("BOT_NAME",), "WORLD WAR") or "WORLD WAR")
    for platform in PLATFORMS:
        token = _token(local, platform)
        if not token:
            missing.append(platform)
            continue
        configs[platform] = {
            "platform": platform,
            "token": str(token).strip(),
            "database_url": str(database_url).strip(),
            "owner_id": _owner_id(local, platform),
            "bot_name": bot_name,
        }

    if missing:
        raise ValueError(
            "Missing bot token(s) for: " + ", ".join(missing)
            + ". Configure all four platform tokens before starting the service."
        )
    return configs
