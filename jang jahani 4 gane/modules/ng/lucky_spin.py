"""Lucky wheel — one spin every 6 hours per player."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

COOLDOWN = timedelta(hours=6)

# (id, label, kind, payload, weight)
# Weights: higher = more common. 50B is ultra-rare (~1%).
PRIZES = [
    ("money_50b", "۵۰ میلیارد پول", "money", 50_000_000_000, 1),   # ~1% — تقریباً هرگز
    ("oil_500", "۵۰۰ بشکه نفت", "oil", 500, 32),                    # رایج
    ("nuke_20", "۲۰ بمب اتم", "item", ("nuke_bomb", 20), 8),
    ("uranium_999", "۹۹۹ اورانیوم", "item", ("res_uranium", 999), 14),  # حدود یک‌سوم نسبت به رایج‌ها
    ("refinery_l10", "۱۰ پالایشگاه نفت بزرگ", "item", ("b_refinery_l", 10), 38),  # رایج‌ترین
    ("money_2b", "۲ میلیارد پول", "money", 2_000_000_000, 7),       # نسبتاً کم‌یاب
]
# وزن‌ها ≈ ۱۰۰: ۵۰میلیارد~1% | نفت~32% | اتم~8% | اورانیوم~14% | پالایشگاه~38% | ۲میلیارد~7%


async def ensure_tables(db) -> None:
    await db.execute(
        """
        CREATE TABLE IF NOT EXISTS ng_lucky_spin (
            player_id BIGINT PRIMARY KEY,
            last_spin_at TEXT,
            last_prize TEXT,
            spin_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )


def _parse_ts(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


async def status(db, pid: int, bypass_cooldown: bool = False) -> dict:
    await ensure_tables(db)
    row = await db.fetchrow("SELECT * FROM ng_lucky_spin WHERE player_id=$1", (int(pid),))
    now = datetime.now(timezone.utc)
    last = _parse_ts((row or {}).get("last_spin_at") if row else None)
    ready, wait_sec = True, 0
    if last and not bypass_cooldown:
        nxt = last + COOLDOWN
        if now < nxt:
            ready = False
            wait_sec = int((nxt - now).total_seconds())
    return {
        "ready": ready,
        "wait_sec": wait_sec,
        "last_prize": (row or {}).get("last_prize"),
        "spin_count": int((row or {}).get("spin_count") or 0),
    }


def format_wait(sec: int) -> str:
    h, r = divmod(max(0, sec), 3600)
    m, s = divmod(r, 60)
    if h:
        return f"{h} ساعت و {m} دقیقه"
    if m:
        return f"{m} دقیقه و {s} ثانیه"
    return f"{s} ثانیه"


async def mark_spin(db, pid: int, prize_label: str) -> None:
    await ensure_tables(db)
    now = datetime.now(timezone.utc).isoformat()
    exists = await db.fetchrow("SELECT player_id FROM ng_lucky_spin WHERE player_id=$1", (int(pid),))
    if exists:
        await db.execute(
            """
            UPDATE ng_lucky_spin
            SET last_spin_at=$1, last_prize=$2, spin_count=COALESCE(spin_count,0)+1
            WHERE player_id=$3
            """,
            (now, prize_label, int(pid)),
        )
    else:
        await db.execute(
            """
            INSERT INTO ng_lucky_spin (player_id, last_spin_at, last_prize, spin_count)
            VALUES ($1,$2,$3,1)
            """,
            (int(pid), now, prize_label),
        )


def pick_prize() -> tuple:
    """Weighted random prize. Returns (id, label, kind, payload) — same shape as before."""
    weights = [int(p[4]) if len(p) > 4 else 1 for p in PRIZES]
    chosen = random.choices(PRIZES, weights=weights, k=1)[0]
    return chosen[0], chosen[1], chosen[2], chosen[3]


def panel_text(st: dict) -> str:
    lines = [
        "🎰 چرخ شانس",
        "━━━━━━━━━━━━",
        "هر ۶ ساعت یک‌بار می‌توانید بچرخانید.",
        "",
        "جوایز ممکن:",
    ]
    for p in PRIZES:
        lines.append(f"• {p[1]}")
    lines.append("")
    if st.get("ready"):
        lines.append("✅ الان می‌توانید بچرخانید!")
    else:
        lines.append(f"⏳ زمان باقی‌مانده: {format_wait(int(st.get('wait_sec') or 0))}")
    if st.get("last_prize"):
        lines.append(f"آخرین جایزه: {st['last_prize']}")
    lines.append(f"تعداد چرخش‌ها: {int(st.get('spin_count') or 0)}")
    return "\n".join(lines)
