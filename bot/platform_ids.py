"""Platform-scoped player IDs so users never collide across messengers."""
from __future__ import annotations

PLAT_CODE = {
    "bale": 1,
    "telegram": 2,
    "splus": 3,
    "rubika": 4,
    "soroush": 3,
}

# 1e15 leaves room for platform external ids up to 15 digits
_NS = 10**15

# Reserved sub-range for Rubika GUIDs mapped through ww_player_identity.
RUBIKA_IDENTITY_BASE = 900_000_000_000_000


def encode_pid(platform: str | None, external_id: int | str) -> int:
    p = PLAT_CODE.get(str(platform or "bale").lower(), 9)
    eid = int(external_id)
    if eid < 0:
        eid = abs(eid)
    return int(p) * _NS + eid


def decode_pid(pid: int) -> tuple[int, int]:
    """Return (platform_code, external_id)."""
    pid = int(pid)
    return pid // _NS, pid % _NS


def platform_name(code: int) -> str:
    for name, c in PLAT_CODE.items():
        if c == code and name != "soroush":
            return name
    return "unknown"


def all_config_owner_pids() -> set[int]:
    """Encoded owner ids for every platform listed in config.OWNER_IDS."""
    out: set[int] = set()
    try:
        import config as _cfg
    except Exception:
        return out
    ids = getattr(_cfg, "OWNER_IDS", {}) or {}
    for plat, raw in ids.items():
        s = str(raw or "").strip()
        if s.isdigit() and int(s) > 0:
            out.add(encode_pid(str(plat), int(s)))
    oid = getattr(_cfg, "OWNER_ID", None)
    if oid is not None:
        try:
            out.add(encode_pid("bale", int(oid)))
        except Exception:
            pass
    return out
