"""Spy (جاسوس) group game for MEGA BOT / Bale."""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import secrets
import time
from typing import Any, Callable, Awaitable

from .spy_words import CATEGORIES, CAT_LABELS, pick_word

log = logging.getLogger(__name__)

TRIGGERS = {
    "spy", "jasos", "جاسوس", "اسپای", "بازی جاسوس", "جاسوس بازی", "حاسوس",
}

CANCEL_TRIGGERS = {
    "لغو", "لغو جاسوس", "لغوجاسوس", "پایان", "پایان جاسوس", "پایانجاسوس",
    "cancel", "cancel spy", "end spy", "end",
}

MENU_TTL = 60
VOTE_TTL = 30
MAX_PLAYERS = 30
MAX_CITIZENS = 15
MAX_SPIES = 15
MIN_PLAYERS = 3

# phases
PH_MENU = "menu"
PH_SETTINGS = "settings"
PH_LOBBY = "lobby"
PH_REVEAL = "reveal"
PH_TALK = "talk"
PH_VOTE_ASK = "vote_ask"
PH_VOTING = "voting"
PH_ENDED = "ended"
PH_CANCELLED = "cancelled"

POINTS_CITIZEN_WIN = 30
POINTS_SPY_WIN = 40


def _norm_fa(text: str) -> str:
    t = (text or "").strip().lower()
    t = t.replace("ي", "ی").replace("ى", "ی").replace("ك", "ک").replace("ة", "ه").replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    t = re.sub(r"[^\w\s\u0600-\u06FF]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def is_spy_trigger(text: str) -> bool:
    n = _norm_fa(text)
    if not n:
        return False
    if n in TRIGGERS:
        return True
    # collapse spaces
    n2 = n.replace(" ", "")
    for tr in TRIGGERS:
        if tr.replace(" ", "") == n2:
            return True
    return False


def is_role_claim_text(text: str) -> bool:
    """Messages that spoil spy role in public chat."""
    n = _norm_fa(text)
    if not n:
        return False
    # exact-ish spoilers
    patterns = (
        "من جاسوسم", "من جاسوس هستم", "من جاسوسم.", "حاسوس", "من حاسوسم",
        "من حاسوس هستم", "من اسپای ام", "من اسپای هستم", "من spy هستم",
        "i am spy", "i'm the spy", "im the spy", "من جاسوسم!",
        "جاسوسم", "حاسوسم", "من نقش جاسوس", "نقش من جاسوس",
    )
    for p in patterns:
        if _norm_fa(p) == n or _norm_fa(p) in n:
            return True
    # short claims
    if n in ("جاسوس", "حاسوس", "اسپای", "spy", "jasos") and len(n) <= 12:
        # only treat as claim when not a pure start trigger handled elsewhere
        return True
    if "جاسوس" in n and any(x in n for x in ("من", "هستم", "هست", "شدم", "نقش")):
        return True
    if "حاسوس" in n:
        return True
    return False


def is_spy_cancel(text: str) -> bool:

    n = _norm_fa(text)
    if not n:
        return False
    if n in CANCEL_TRIGGERS:
        return True
    n2 = n.replace(" ", "")
    for tr in CANCEL_TRIGGERS:
        if tr.replace(" ", "") == n2:
            return True
    return False


def word_leaked(message: str, secret: str) -> bool:
    """True if secret word appears as whole token or contiguous substring after normalize."""
    msg = _norm_fa(message)
    sec = _norm_fa(secret)
    if not msg or not sec or len(sec) < 2:
        return False
    if sec == msg:
        return True
    # token boundary
    tokens = msg.split()
    if sec in tokens:
        return True
    # multi-word secret
    if " " in sec and sec in msg:
        return True
    # single token contained as whole word via regex
    try:
        if re.search(rf"(?<!\w){re.escape(sec)}(?!\w)", msg):
            return True
    except Exception:
        pass
    return False


def default_settings() -> dict:
    return {
        "citizens": 2,
        "spies": 1,
        "time_min": 5,
        "categories": {k: True for k in CATEGORIES},
        "random_all": False,
    }


def settings_summary(cfg: dict) -> str:
    cats = cfg.get("categories") or {}
    if cfg.get("random_all"):
        cat_txt = "همه (تصادفی)"
    else:
        on = [CAT_LABELS.get(k, k) for k, v in cats.items() if v]
        cat_txt = "، ".join(on[:8]) + ("…" if len(on) > 8 else "")
        if not on:
            cat_txt = "هیچ (پیش‌فرض همه)"
    return (
        f"👥 شهروند: {int(cfg.get('citizens') or 0)}\n"
        f"🕵️ جاسوس: {int(cfg.get('spies') or 0)}\n"
        f"⏱ زمان دور (دقیقه): {int(cfg.get('time_min') or 5)}\n"
        f"🏷 دسته‌ها: {cat_txt}\n"
        f"Σ بازیکن لازم: {int(cfg.get('citizens') or 0) + int(cfg.get('spies') or 0)}"
    )


class SpyGameManager:
    def __init__(self, bot: Any) -> None:
        self.bot = bot
        self.db = bot.db
        self.api = bot.api
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def _lock(self, game_id: str) -> asyncio.Lock:
        if game_id not in self._locks:
            self._locks[game_id] = asyncio.Lock()
        return self._locks[game_id]

    async def ensure_tables(self) -> None:
        await self.db.pool.execute(
            """
            CREATE TABLE IF NOT EXISTS spy_games (
              game_id TEXT PRIMARY KEY,
              chat_id BIGINT NOT NULL,
              host_id BIGINT NOT NULL,
              phase TEXT NOT NULL,
              settings JSONB NOT NULL DEFAULT '{}'::jsonb,
              secret_word TEXT,
              secret_category TEXT,
              turn_order JSONB NOT NULL DEFAULT '[]'::jsonb,
              turn_index INTEGER NOT NULL DEFAULT 0,
              menu_expires_at DOUBLE PRECISION,
              vote_expires_at DOUBLE PRECISION,
              main_message_id BIGINT,
              lobby_message_id BIGINT,
              extra JSONB NOT NULL DEFAULT '{}'::jsonb,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE INDEX IF NOT EXISTS spy_games_chat_phase_idx ON spy_games (chat_id, phase);
            CREATE TABLE IF NOT EXISTS spy_players (
              game_id TEXT NOT NULL,
              user_id BIGINT NOT NULL,
              display_name TEXT NOT NULL DEFAULT '',
              role TEXT,
              seen_role BOOLEAN NOT NULL DEFAULT FALSE,
              vote_ask TEXT,
              vote_target BIGINT,
              PRIMARY KEY (game_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS spy_scores (
              user_id BIGINT PRIMARY KEY,
              display_name TEXT NOT NULL DEFAULT '',
              games INTEGER NOT NULL DEFAULT 0,
              wins INTEGER NOT NULL DEFAULT 0,
              losses INTEGER NOT NULL DEFAULT 0,
              points INTEGER NOT NULL DEFAULT 0,
              times_spy INTEGER NOT NULL DEFAULT 0,
              times_citizen INTEGER NOT NULL DEFAULT 0,
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )

    async def active_game(self, chat_id: int) -> dict | None:
        row = await self.db.pool.fetchrow(
            """
            SELECT * FROM spy_games
            WHERE chat_id=$1 AND phase NOT IN ('ended','cancelled')
            ORDER BY created_at DESC LIMIT 1
            """,
            int(chat_id),
        )
        return dict(row) if row else None

    async def get_game(self, game_id: str) -> dict | None:
        row = await self.db.pool.fetchrow("SELECT * FROM spy_games WHERE game_id=$1", game_id)
        return dict(row) if row else None

    async def players(self, game_id: str) -> list[dict]:
        rows = await self.db.pool.fetch(
            "SELECT * FROM spy_players WHERE game_id=$1 ORDER BY display_name", game_id
        )
        return [dict(r) for r in rows]

    def cb(self, game_id: str, *parts: str) -> str:
        return "spy:" + ":".join([game_id, *[str(p) for p in parts]])

    def kb(self, rows: list[list[tuple[str, str]]]) -> dict:
        from .keyboards import inline
        return inline([[(a, b) for a, b in row] for row in rows])

    async def open_menu(self, chat_id: int, host_id: int, host_name: str) -> None:
        await self.ensure_tables()
        existing = await self.active_game(chat_id)
        if existing:
            await self.bot.safe_send(
                chat_id,
                "⚠️ در این گروه یک بازی جاسوس فعال است. اول آن را تمام یا لغو کنید.\nبرای لغو یا تمام کردن بازی در گروه بنویس:\nلغو | لغو جاسوس | پایان | پایان جاسوس",
                parse_mode=None,
            )
            return
        game_id = secrets.token_hex(4)
        expires = time.time() + MENU_TTL
        cfg = default_settings()
        await self.db.pool.execute(
            """
            INSERT INTO spy_games (game_id, chat_id, host_id, phase, settings, menu_expires_at)
            VALUES ($1,$2,$3,$4,$5::jsonb,$6)
            """,
            game_id,
            int(chat_id),
            int(host_id),
            PH_MENU,
            json.dumps(cfg, ensure_ascii=False),
            expires,
        )
        text = (
            "به جاسوس خوش آمدید! 🕵️\n\n"
            "لطفاً از منوها و دکمه‌های زیر تنظیمات موردنظر خود را انتخاب کنید.\n"
            f"⏱ اعتبار منو: {MENU_TTL} ثانیه"
        )
        markup = self.kb([
            [("📖 راهنمای کامل جاسوس", self.cb(game_id, "help"))],
            [("⚙️ تنظیمات و شروع بازی", self.cb(game_id, "settings"))],
        ])
        sent = await self.bot.safe_send(chat_id, text, markup, parse_mode=None, skip_ad=True)
        mid = None
        if isinstance(sent, dict):
            mid = sent.get("message_id") or (sent.get("result") or {}).get("message_id")
        if mid:
            await self.db.pool.execute(
                "UPDATE spy_games SET main_message_id=$1, updated_at=NOW() WHERE game_id=$2",
                int(mid), game_id,
            )
        # expire task
        self._tasks[f"exp:{game_id}"] = asyncio.create_task(self._expire_menu(game_id))
        try:
            from .owner_logs import OwnerLogs
            ol = getattr(self.bot, "owner_logs", None) or OwnerLogs(self.bot)
            await ol.notify_spy_start(host_name or str(host_id), f"chat:{chat_id}")
        except Exception:
            log.exception("spy owner log")

    async def _expire_menu(self, game_id: str) -> None:
        await asyncio.sleep(MENU_TTL + 1)
        try:
            g = await self.get_game(game_id)
            if not g or g.get("phase") not in (PH_MENU, PH_SETTINGS):
                return
            await self.db.pool.execute(
                "UPDATE spy_games SET phase=$1, updated_at=NOW() WHERE game_id=$2",
                PH_CANCELLED, game_id,
            )
            mid = g.get("main_message_id")
            chat_id = int(g["chat_id"])
            if mid:
                try:
                    await self.bot.safe_edit(chat_id, int(mid), "⏱ منوی جاسوس منقضی شد. برای شروع دوباره «جاسوس» را بفرستید.", None)
                except Exception:
                    pass
        except Exception:
            log.exception("spy menu expire")

    def help_text(self) -> str:
        return (
            "🕵️ راهنمای کامل بازی جاسوس\n"
            "━━━━━━━━━━━━\n"
            "🎯 هدف\n"
            "شهروندان یک کلمه مشترک دارند و باید جاسوس را پیدا کنند.\n"
            "جاسوس‌ها کلمه را نمی‌دانند و باید خود را پنهان کنند یا از حرف دیگران حدس بزنند.\n\n"
            "1️⃣ ورود: در گروه بنویسید جاسوس / spy\n"
            "2️⃣ تنظیم تعداد شهروند، جاسوس، زمان و دسته‌بندی کلمات\n"
            "3️⃣ شروع لابی و پیوستن بازیکنان (حداقل ۳ نفر (۲ شهروند + ۱ جاسوس))\n"
            "4️⃣ مشاهده نقش با دکمه (فقط برای خودتان / پاپ‌آپ)\n"
            "5️⃣ نوبت صحبت — بدون گفتن کلمه اصلی!\n"
            "6️⃣ رأی برای ادامه یا رفتن به رأی‌گیری\n"
            "7️⃣ رأی به فرد مشکوک (۳۰ ثانیه)\n\n"
            "🏆 امتیاز: برد شهروند ۳۰ | برد جاسوس ۴۰\n"
            "⚠️ اگر کسی کلمه اصلی را بگوید بازی فوراً تمام می‌شود.\n"
            "حداکثر ۳۰ بازیکن — هر گروه فقط یک بازی فعال."
        )

    async def _settings_text(self, g: dict) -> str:
        cfg = g.get("settings") or {}
        if isinstance(cfg, str):
            cfg = json.loads(cfg)
        return (
            "⚙️ تنظیمات بازی جاسوس\n\n"
            + settings_summary(cfg)
            + "\n\nمقادیر را تنظیم کنید سپس «شروع بازی» را بزنید."
        )

    def _settings_kb(self, game_id: str, cfg: dict) -> dict:
        return self.kb([
            [("👥 شهروندان: " + str(cfg.get("citizens", 2)), self.cb(game_id, "cit", "cycle"))],
            [("🕵️ جاسوس‌ها: " + str(cfg.get("spies", 1)), self.cb(game_id, "spy", "cycle"))],
            [("⏱ زمان: " + str(cfg.get("time_min", 5)) + " دقیقه", self.cb(game_id, "time", "cycle"))],
            [("🏷 دسته‌بندی‌ها", self.cb(game_id, "cats"))],
            [("▶️ شروع بازی (لابی)", self.cb(game_id, "start_lobby"))],
            [("❌ بستن", self.cb(game_id, "cancel"))],
        ])

    async def handle_callback(self, query: dict) -> bool:
        data = (query.get("data") or "").strip()
        if not data.startswith("spy:"):
            return False
        await self.ensure_tables()
        parts = data.split(":")
        if len(parts) < 3:
            return True
        game_id = parts[1]
        action = parts[2]
        extra = parts[3:] if len(parts) > 3 else []
        user = query.get("from") or {}
        uid = int(user.get("id") or 0)
        name = (user.get("first_name") or user.get("username") or str(uid))[:40]
        message = query.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = int(chat.get("id") or 0)
        mid = int(message.get("message_id") or 0)
        cb_id = query.get("id")

        g = await self.get_game(game_id)
        if not g or g.get("phase") in (PH_ENDED, PH_CANCELLED):
            await self.bot._cb_alert(cb_id, "این بازی دیگر فعال نیست.")
            return True
        if int(g["chat_id"]) != chat_id:
            await self.bot._cb_alert(cb_id, "⛔ این منو مربوط به این گروه نیست.")
            return True

        # menu expiry
        if g.get("phase") in (PH_MENU, PH_SETTINGS):
            exp = float(g.get("menu_expires_at") or 0)
            if exp and time.time() > exp:
                await self.bot._cb_alert(cb_id, "⏱ منو منقضی شده است.")
                await self.db.pool.execute(
                    "UPDATE spy_games SET phase=$1 WHERE game_id=$2", PH_CANCELLED, game_id
                )
                return True

        async with self._lock(game_id):
            g = await self.get_game(game_id)
            if not g:
                await self.bot._cb_alert(cb_id, "بازی یافت نشد.")
                return True
            cfg = g.get("settings") or {}
            if isinstance(cfg, str):
                cfg = json.loads(cfg)

            if action == "help":
                await self.bot._cb_ack(cb_id)
                await self.bot.safe_send(chat_id, self.help_text(), parse_mode=None, skip_ad=True)
                return True

            if action == "settings":
                await self.db.pool.execute(
                    "UPDATE spy_games SET phase=$1, updated_at=NOW() WHERE game_id=$2",
                    PH_SETTINGS, game_id,
                )
                await self.bot._cb_ack(cb_id)
                await self.bot.safe_edit(
                    chat_id, mid, await self._settings_text({**g, "settings": cfg}),
                    self._settings_kb(game_id, cfg),
                )
                return True

            if action == "cit" and extra[:1] == ["cycle"]:
                n = int(cfg.get("citizens") or 2)
                n = 2 if n >= MAX_CITIZENS else n + 1
                if n + int(cfg.get("spies") or 1) > MAX_PLAYERS:
                    n = 1
                cfg["citizens"] = n
                await self._save_settings(game_id, cfg)
                await self.bot._cb_ack(cb_id, f"شهروند: {n}")
                await self.bot.safe_edit(chat_id, mid, await self._settings_text({**g, "settings": cfg}), self._settings_kb(game_id, cfg))
                return True

            if action == "spy" and extra[:1] == ["cycle"]:
                n = int(cfg.get("spies") or 1)
                n = 1 if n >= MAX_SPIES else n + 1
                if n + int(cfg.get("citizens") or 1) > MAX_PLAYERS:
                    n = 1
                cfg["spies"] = n
                await self._save_settings(game_id, cfg)
                await self.bot._cb_ack(cb_id, f"جاسوس: {n}")
                await self.bot.safe_edit(chat_id, mid, await self._settings_text({**g, "settings": cfg}), self._settings_kb(game_id, cfg))
                return True

            if action == "time" and extra[:1] == ["cycle"]:
                opts = [3, 5, 7, 10, 15]
                cur = int(cfg.get("time_min") or 5)
                cfg["time_min"] = opts[(opts.index(cur) + 1) % len(opts)] if cur in opts else 5
                await self._save_settings(game_id, cfg)
                await self.bot._cb_ack(cb_id)
                await self.bot.safe_edit(chat_id, mid, await self._settings_text({**g, "settings": cfg}), self._settings_kb(game_id, cfg))
                return True

            if action == "cats":
                await self.bot._cb_ack(cb_id)
                await self.bot.safe_edit(chat_id, mid, "🏷 دسته‌بندی کلمات را روشن/خاموش کنید:", self._cats_kb(game_id, cfg))
                return True

            if action == "cat":
                key = extra[0] if extra else ""
                if key == "all":
                    cfg["random_all"] = not bool(cfg.get("random_all"))
                elif key in CATEGORIES:
                    cats = dict(cfg.get("categories") or {})
                    cats[key] = not bool(cats.get(key, True))
                    cfg["categories"] = cats
                await self._save_settings(game_id, cfg)
                await self.bot._cb_ack(cb_id)
                await self.bot.safe_edit(chat_id, mid, "🏷 دسته‌بندی کلمات:", self._cats_kb(game_id, cfg))
                return True

            if action == "catback":
                await self.bot._cb_ack(cb_id)
                await self.bot.safe_edit(chat_id, mid, await self._settings_text({**g, "settings": cfg}), self._settings_kb(game_id, cfg))
                return True

            if action == "cancel":
                await self._cancel_game(game_id, chat_id, mid)
                await self.bot._cb_ack(cb_id, "لغو شد")
                return True

            if action == "start_lobby":
                cit = int(cfg.get("citizens") or 0)
                sp = int(cfg.get("spies") or 0)
                if cit < 1 or sp < 1 or cit + sp < MIN_PLAYERS or cit + sp > MAX_PLAYERS:
                    await self.bot._cb_alert(cb_id, f"تعداد نامعتبر. حداقل {MIN_PLAYERS} بازیکن (پیش‌فرض و حداقل پیشنهادی: ۲ شهروند و ۱ جاسوس).")
                    return True
                await self.bot._cb_ack(cb_id)
                await self._open_lobby(game_id, chat_id, uid, name, cfg)
                return True

            if action == "join":
                await self._join(game_id, g, uid, name, cb_id, chat_id, mid)
                return True

            if action == "leave":
                await self._leave(game_id, uid, cb_id, chat_id, mid)
                return True

            if action == "begin":
                if int(g.get("host_id") or 0) != uid:
                    # allow any player in lobby to start if host absent — prefer host
                    pl = await self.players(game_id)
                    if not any(int(p["user_id"]) == uid for p in pl):
                        await self.bot._cb_alert(cb_id, "فقط اعضای لابی.")
                        return True
                await self._begin_game(game_id, g, cb_id, chat_id, mid)
                return True

            if action == "role":
                await self._show_role(game_id, uid, cb_id, chat_id)
                return True

            if action == "spoke":
                await self._spoke(game_id, g, uid, cb_id, chat_id, mid)
                return True

            if action == "vask":
                choice = extra[0] if extra else ""
                await self._vote_ask(game_id, g, uid, choice, cb_id, chat_id, mid)
                return True

            if action == "vote":
                target = int(extra[0]) if extra else 0
                await self._cast_vote(game_id, g, uid, target, cb_id, chat_id, mid)
                return True

        await self.bot._cb_ack(cb_id)
        return True

    def _cats_kb(self, game_id: str, cfg: dict) -> dict:
        cats = cfg.get("categories") or {}
        rows = []
        pair = []
        for key, label in CAT_LABELS.items():
            if key == "all":
                continue
            on = bool(cats.get(key, True))
            mark = "✅" if on else "❌"
            pair.append((f"{mark} {label}", self.cb(game_id, "cat", key)))
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        rnd = "✅" if cfg.get("random_all") else "❌"
        rows.append([(f"{rnd} همه موارد (تصادفی)", self.cb(game_id, "cat", "all"))])
        rows.append([("↩️ بازگشت", self.cb(game_id, "catback"))])
        return self.kb(rows)

    async def _save_settings(self, game_id: str, cfg: dict) -> None:
        await self.db.pool.execute(
            "UPDATE spy_games SET settings=$1::jsonb, updated_at=NOW() WHERE game_id=$2",
            json.dumps(cfg, ensure_ascii=False), game_id,
        )

    async def _cancel_game(self, game_id: str, chat_id: int, mid: int | None) -> None:
        await self.db.pool.execute(
            "UPDATE spy_games SET phase=$1, updated_at=NOW() WHERE game_id=$2",
            PH_CANCELLED, game_id,
        )
        await self.db.pool.execute("DELETE FROM spy_players WHERE game_id=$1", game_id)
        if mid:
            try:
                await self.bot.safe_edit(chat_id, int(mid), "❌ لابی/بازی جاسوس لغو شد.", None)
            except Exception:
                pass
            try:
                await self.api.delete_message(chat_id, int(mid))
            except Exception:
                pass

    async def cancel_all_in_chat(self, chat_id: int) -> int:
        """Cancel every non-ended spy game in this group. Returns count cancelled."""
        await self.ensure_tables()
        rows = await self.db.pool.fetch(
            """
            SELECT game_id, main_message_id, lobby_message_id FROM spy_games
            WHERE chat_id=$1 AND phase NOT IN ('ended','cancelled')
            """,
            int(chat_id),
        )
        n = 0
        for r in rows or []:
            gid = r["game_id"]
            mid = r.get("main_message_id") or r.get("lobby_message_id")
            await self._cancel_game(gid, int(chat_id), int(mid) if mid else None)
            n += 1
        # safety: mark any leftover active rows cancelled
        await self.db.pool.execute(
            """
            UPDATE spy_games SET phase=$1, updated_at=NOW()
            WHERE chat_id=$2 AND phase NOT IN ('ended','cancelled')
            """,
            PH_CANCELLED, int(chat_id),
        )
        return n

    async def _lobby_text(self, game_id: str, cfg: dict) -> str:
        pl = await self.players(game_id)
        need = int(cfg.get("citizens") or 0) + int(cfg.get("spies") or 0)
        lines = [
            "🕵️ لابی بازی جاسوس",
            "",
            "لطفاً صبر کنید تا بازیکنان به لابی بپیوندند.",
            f"ظرفیت لازم: {need} نفر | الان: {len(pl)}",
            "",
            "اعضای فعلی:",
        ]
        if not pl:
            lines.append("— هنوز کسی نپیوسته —")
        else:
            for i, p in enumerate(pl, 1):
                lines.append(f"{i}. {p.get('display_name') or p['user_id']}")
        return "\n".join(lines)

    def _lobby_kb(self, game_id: str) -> dict:
        return self.kb([
            [("✅ پیوستن به بازی", self.cb(game_id, "join")), ("🚪 خروج", self.cb(game_id, "leave"))],
            [("▶️ شروع بازی", self.cb(game_id, "begin"))],
            [("❌ لغو لابی", self.cb(game_id, "cancel"))],
        ])

    async def _open_lobby(self, game_id: str, chat_id: int, host_id: int, host_name: str, cfg: dict) -> None:
        await self.db.pool.execute(
            "UPDATE spy_games SET phase=$1, updated_at=NOW() WHERE game_id=$2",
            PH_LOBBY, game_id,
        )
        await self.db.pool.execute("DELETE FROM spy_players WHERE game_id=$1", game_id)
        await self.db.pool.execute(
            """
            INSERT INTO spy_players (game_id, user_id, display_name)
            VALUES ($1,$2,$3) ON CONFLICT DO NOTHING
            """,
            game_id, int(host_id), host_name,
        )
        text = await self._lobby_text(game_id, cfg)
        sent = await self.bot.safe_send(chat_id, text, self._lobby_kb(game_id), parse_mode=None, skip_ad=True)
        mid = None
        if isinstance(sent, dict):
            mid = sent.get("message_id") or (sent.get("result") or {}).get("message_id")
        if mid:
            await self.db.pool.execute(
                "UPDATE spy_games SET lobby_message_id=$1, main_message_id=$1 WHERE game_id=$2",
                int(mid), game_id,
            )

    async def _join(self, game_id: str, g: dict, uid: int, name: str, cb_id, chat_id, mid) -> None:
        if g.get("phase") != PH_LOBBY:
            await self.bot._cb_alert(cb_id, "لابی فعال نیست.")
            return
        cfg = g.get("settings") or {}
        if isinstance(cfg, str):
            cfg = json.loads(cfg)
        pl = await self.players(game_id)
        if any(int(p["user_id"]) == uid for p in pl):
            await self.bot._cb_alert(cb_id, "قبلاً عضو شدی.")
            return
        need = int(cfg.get("citizens") or 0) + int(cfg.get("spies") or 0)
        if len(pl) >= min(MAX_PLAYERS, need if need >= MIN_PLAYERS else MAX_PLAYERS):
            if len(pl) >= need:
                await self.bot._cb_alert(cb_id, "ظرفیت لابی پر است.")
                return
        if len(pl) >= MAX_PLAYERS:
            await self.bot._cb_alert(cb_id, "حداکثر ۳۰ نفر.")
            return
        await self.db.pool.execute(
            "INSERT INTO spy_players (game_id, user_id, display_name) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING",
            game_id, uid, name,
        )
        await self.bot._cb_ack(cb_id, "پیوستی ✅")
        await self.bot.safe_edit(chat_id, mid, await self._lobby_text(game_id, cfg), self._lobby_kb(game_id))

    async def _leave(self, game_id: str, uid: int, cb_id, chat_id, mid) -> None:
        g = await self.get_game(game_id)
        if not g or g.get("phase") != PH_LOBBY:
            await self.bot._cb_alert(cb_id, "لابی فعال نیست.")
            return
        await self.db.pool.execute(
            "DELETE FROM spy_players WHERE game_id=$1 AND user_id=$2", game_id, uid
        )
        cfg = g.get("settings") or {}
        if isinstance(cfg, str):
            cfg = json.loads(cfg)
        await self.bot._cb_ack(cb_id, "خارج شدی")
        await self.bot.safe_edit(chat_id, mid, await self._lobby_text(game_id, cfg), self._lobby_kb(game_id))


    async def _recent_spy_ids(self, chat_id: int, limit_games: int = 5) -> set[int]:
        """Players who were spy in the last N finished/cancelled games in this chat."""
        try:
            rows = await self.db.pool.fetch(
                """
                SELECT game_id FROM spy_games
                WHERE chat_id=$1 AND phase IN ('ended', 'cancelled')
                  AND secret_word IS NOT NULL
                ORDER BY created_at DESC
                LIMIT $2
                """,
                int(chat_id), int(limit_games),
            )
            gids = [r["game_id"] for r in (rows or [])]
            if not gids:
                return set()
            spies = await self.db.pool.fetch(
                """
                SELECT DISTINCT user_id FROM spy_players
                WHERE game_id = ANY($1::text[]) AND role = 'spy'
                """,
                gids,
            )
            return {int(r["user_id"]) for r in (spies or [])}
        except Exception:
            log.exception("recent spy ids")
            return set()

    async def _recent_words(self, chat_id: int, limit: int = 40) -> set[str]:
        try:
            rows = await self.db.pool.fetch(
                """
                SELECT secret_word FROM spy_games
                WHERE chat_id=$1 AND secret_word IS NOT NULL AND secret_word <> ''
                ORDER BY created_at DESC
                LIMIT $2
                """,
                int(chat_id), int(limit),
            )
            return {str(r["secret_word"]).strip() for r in (rows or []) if r.get("secret_word")}
        except Exception:
            return set()

    def _assign_spies(self, player_ids: list[int], spies_n: int, avoid: set[int]) -> set[int]:
        ids = list(player_ids)
        random.shuffle(ids)
        prefer = [i for i in ids if i not in avoid]
        rest = [i for i in ids if i in avoid]
        ordered = prefer + rest  # avoid-recent last
        n = min(int(spies_n), len(ordered))
        return set(ordered[:n])

    def _order_turns(self, player_ids: list[int], spy_ids: set[int]) -> list[int]:
        """First speaker is never a spy when possible; spies at 2nd+ positions."""
        spies = [i for i in player_ids if i in spy_ids]
        citizens = [i for i in player_ids if i not in spy_ids]
        random.shuffle(spies)
        random.shuffle(citizens)
        if not citizens:
            random.shuffle(spies)
            return spies
        first = citizens[0]
        rest = citizens[1:] + spies
        random.shuffle(rest)
        return [first] + rest

    async def _begin_game(self, game_id: str, g: dict, cb_id, chat_id, mid) -> None:
        if g.get("phase") != PH_LOBBY:
            await self.bot._cb_alert(cb_id, "الان نمی‌شود شروع کرد.")
            return
        cfg = g.get("settings") or {}
        if isinstance(cfg, str):
            cfg = json.loads(cfg)
        pl = await self.players(game_id)
        need = int(cfg.get("citizens") or 0) + int(cfg.get("spies") or 0)
        if len(pl) < MIN_PLAYERS:
            await self.bot._cb_alert(cb_id, f"حداقل {MIN_PLAYERS} بازیکن لازم است.")
            return
        if len(pl) != need:
            await self.bot._cb_alert(cb_id, f"باید دقیقاً {need} بازیکن باشد (الان {len(pl)}).")
            return
        # pick non-repeating word
        enabled = []
        if cfg.get("random_all"):
            enabled = list(CATEGORIES.keys())
        else:
            enabled = [k for k, v in (cfg.get("categories") or {}).items() if v]
        used = await self._recent_words(chat_id, 40)
        cat, word = pick_word(enabled, exclude=used)
        # roles — avoid recent spies when possible
        ids = [int(p["user_id"]) for p in pl]
        spies_n = int(cfg.get("spies") or 1)
        avoid = await self._recent_spy_ids(chat_id, 5)
        spy_ids = self._assign_spies(ids, spies_n, avoid)
        for p in pl:
            role = "spy" if int(p["user_id"]) in spy_ids else "citizen"
            await self.db.pool.execute(
                "UPDATE spy_players SET role=$1, seen_role=FALSE, vote_ask=NULL, vote_target=NULL WHERE game_id=$2 AND user_id=$3",
                role, game_id, int(p["user_id"]),
            )
        # turn order: spy never first when a citizen exists
        order = self._order_turns(ids, spy_ids)
        await self.db.pool.execute(
            """
            UPDATE spy_games SET phase=$1, secret_word=$2, secret_category=$3,
              turn_order=$4::jsonb, turn_index=0, updated_at=NOW()
            WHERE game_id=$5
            """,
            PH_REVEAL, word, cat, json.dumps(order), game_id,
        )
        await self.bot._cb_ack(cb_id, "شروع شد")
        names = {int(p["user_id"]): p.get("display_name") for p in pl}
        first = order[0]
        text = (
            "💥 برای مشاهده نقش و کلمه خود روی دکمه شیشه‌ای زیر کلیک کنید.\n\n"
            f"نوبت مشاهده: از همه بازیکنان\n"
            f"(اولین گوینده بعداً: {names.get(first, first)})"
        )
        markup = self.kb([[("👁 مشاهده نقش من", self.cb(game_id, "role"))]])
        await self.bot.safe_edit(chat_id, mid, text, markup)

    async def _show_role(self, game_id: str, uid: int, cb_id, chat_id) -> None:
        g = await self.get_game(game_id)
        if not g or g.get("phase") != PH_REVEAL:
            await self.bot._cb_alert(cb_id, "الان مرحله نقش نیست.")
            return
        row = await self.db.pool.fetchrow(
            "SELECT * FROM spy_players WHERE game_id=$1 AND user_id=$2", game_id, uid
        )
        if not row:
            await self.bot._cb_alert(cb_id, "تو در این بازی نیستی.")
            return
        if row.get("seen_role"):
            await self.bot._cb_alert(cb_id, "قبلاً نقشت را دیدی.")
            return
        role = row.get("role")
        word = g.get("secret_word") or "?"
        if role == "spy":
            msg = "🔴 شما جاسوس هستید!\n\nشما کلمه اصلی را نمی‌دانید."
        else:
            msg = f"🟢 شما شهروند هستید!\n\nکلمه شما:\n«{word}»"
        await self.bot._cb_alert(cb_id, msg)
        await self.db.pool.execute(
            "UPDATE spy_players SET seen_role=TRUE WHERE game_id=$1 AND user_id=$2",
            game_id, uid,
        )
        # if all seen -> talk
        left = await self.db.pool.fetchval(
            "SELECT COUNT(*) FROM spy_players WHERE game_id=$1 AND COALESCE(seen_role,false)=false",
            game_id,
        )
        if int(left or 0) == 0:
            await self._start_talk(game_id, chat_id)

    async def _start_talk(self, game_id: str, chat_id: int) -> None:
        g = await self.get_game(game_id)
        if not g:
            return
        order = g.get("turn_order") or []
        if isinstance(order, str):
            order = json.loads(order)
        idx = 0
        await self.db.pool.execute(
            "UPDATE spy_games SET phase=$1, turn_index=$2, updated_at=NOW() WHERE game_id=$3",
            PH_TALK, idx, game_id,
        )
        pl = await self.players(game_id)
        names = {int(p["user_id"]): p.get("display_name") for p in pl}
        uid = int(order[idx])
        name = names.get(uid, str(uid))
        text = f"آماده برای بازی! 🎮\n\n{name} شروع کن!\nنوبت توعه!"
        markup = self.kb([[("✅ صحبت کردم، تموم شد", self.cb(game_id, "spoke"))]])
        sent = await self.bot.safe_send(chat_id, text, markup, parse_mode=None, skip_ad=True)
        mid = None
        if isinstance(sent, dict):
            mid = sent.get("message_id") or (sent.get("result") or {}).get("message_id")
        if mid:
            await self.db.pool.execute(
                "UPDATE spy_games SET main_message_id=$1 WHERE game_id=$2", int(mid), game_id
            )

    async def _spoke(self, game_id: str, g: dict, uid: int, cb_id, chat_id, mid) -> None:
        if g.get("phase") != PH_TALK:
            await self.bot._cb_alert(cb_id, "الان نوبت صحبت نیست.")
            return
        order = g.get("turn_order") or []
        if isinstance(order, str):
            order = json.loads(order)
        idx = int(g.get("turn_index") or 0)
        if idx >= len(order) or int(order[idx]) != uid:
            await self.bot._cb_alert(cb_id, "❌ این منوی جاسوس برای شما نیست!")
            return
        await self.bot._cb_ack(cb_id)
        try:
            await self.api.delete_message(chat_id, int(mid))
        except Exception:
            try:
                await self.bot.safe_edit(chat_id, mid, "نوبت بعدی…", None)
            except Exception:
                pass
        idx += 1
        if idx >= len(order):
            await self._start_vote_ask(game_id, chat_id)
            return
        await self.db.pool.execute(
            "UPDATE spy_games SET turn_index=$1, updated_at=NOW() WHERE game_id=$2",
            idx, game_id,
        )
        pl = await self.players(game_id)
        names = {int(p["user_id"]): p.get("display_name") for p in pl}
        nuid = int(order[idx])
        text = f"نوبت: {names.get(nuid, nuid)}\nنوبت توعه!"
        markup = self.kb([[("✅ صحبت کردم، تموم شد", self.cb(game_id, "spoke"))]])
        sent = await self.bot.safe_send(chat_id, text, markup, parse_mode=None, skip_ad=True)
        mid2 = None
        if isinstance(sent, dict):
            mid2 = sent.get("message_id") or (sent.get("result") or {}).get("message_id")
        if mid2:
            await self.db.pool.execute(
                "UPDATE spy_games SET main_message_id=$1 WHERE game_id=$2", int(mid2), game_id
            )

    async def _start_vote_ask(self, game_id: str, chat_id: int) -> None:
        await self.db.pool.execute(
            "UPDATE spy_games SET phase=$1, updated_at=NOW() WHERE game_id=$2",
            PH_VOTE_ASK, game_id,
        )
        await self.db.pool.execute(
            "UPDATE spy_players SET vote_ask=NULL WHERE game_id=$1", game_id
        )
        text = await self._vote_ask_text(game_id)
        markup = self.kb([
            [("✅ بله، بریم برای رأی‌گیری", self.cb(game_id, "vask", "yes"))],
            [("🔄 خیر، ادامه بازی", self.cb(game_id, "vask", "no"))],
        ])
        sent = await self.bot.safe_send(chat_id, text, markup, parse_mode=None, skip_ad=True)
        mid = None
        if isinstance(sent, dict):
            mid = sent.get("message_id") or (sent.get("result") or {}).get("message_id")
        if mid:
            await self.db.pool.execute(
                "UPDATE spy_games SET main_message_id=$1 WHERE game_id=$2", int(mid), game_id
            )

    async def _vote_ask_text(self, game_id: str) -> str:
        rows = await self.db.pool.fetch(
            "SELECT vote_ask FROM spy_players WHERE game_id=$1", game_id
        )
        yes = sum(1 for r in rows if r["vote_ask"] == "yes")
        no = sum(1 for r in rows if r["vote_ask"] == "no")
        return (
            "خب...\nآماده‌اید جاسوس را پیدا کنید؟ 🕵️\n\n"
            f"✅ {yes} نفر موافق رأی‌گیری\n"
            f"🔄 {no} نفر موافق ادامه بازی"
        )

    async def _vote_ask(self, game_id: str, g: dict, uid: int, choice: str, cb_id, chat_id, mid) -> None:
        if g.get("phase") != PH_VOTE_ASK:
            await self.bot._cb_alert(cb_id, "رأی‌گیری این مرحله فعال نیست.")
            return
        if choice not in ("yes", "no"):
            await self.bot._cb_ack(cb_id)
            return
        row = await self.db.pool.fetchrow(
            "SELECT user_id, vote_ask FROM spy_players WHERE game_id=$1 AND user_id=$2",
            game_id, uid,
        )
        if not row:
            await self.bot._cb_alert(cb_id, "تو در بازی نیستی.")
            return
        if row.get("vote_ask"):
            await self.bot._cb_alert(cb_id, "قبلاً رأی دادی.")
            return
        await self.db.pool.execute(
            "UPDATE spy_players SET vote_ask=$1 WHERE game_id=$2 AND user_id=$3",
            choice, game_id, uid,
        )
        await self.bot._cb_ack(cb_id, "ثبت شد")
        markup = self.kb([
            [("✅ بله، بریم برای رأی‌گیری", self.cb(game_id, "vask", "yes"))],
            [("🔄 خیر، ادامه بازی", self.cb(game_id, "vask", "no"))],
        ])
        await self.bot.safe_edit(chat_id, mid, await self._vote_ask_text(game_id), markup)
        # check all voted
        rows = await self.db.pool.fetch("SELECT vote_ask FROM spy_players WHERE game_id=$1", game_id)
        if any(not r.get("vote_ask") for r in rows):
            return
        yes = sum(1 for r in rows if r["vote_ask"] == "yes")
        no = sum(1 for r in rows if r["vote_ask"] == "no")
        if yes > no:
            await self._start_voting(game_id, chat_id, mid)
        else:
            # another talk round
            await self.db.pool.execute(
                "UPDATE spy_players SET vote_ask=NULL WHERE game_id=$1", game_id
            )
            await self.bot.safe_edit(chat_id, mid, "🔄 رأی به ادامه بازی — دور جدید گفتگو!", None)
            await self._start_talk(game_id, chat_id)

    async def _start_voting(self, game_id: str, chat_id: int, mid: int) -> None:
        await self.db.pool.execute(
            """
            UPDATE spy_games SET phase=$1, vote_expires_at=$2, updated_at=NOW() WHERE game_id=$3
            """,
            PH_VOTING, time.time() + VOTE_TTL, game_id,
        )
        await self.db.pool.execute(
            "UPDATE spy_players SET vote_target=NULL WHERE game_id=$1", game_id
        )
        text, markup = await self._voting_view(game_id)
        await self.bot.safe_edit(chat_id, mid, text, markup)
        self._tasks[f"vote:{game_id}"] = asyncio.create_task(self._vote_timeout(game_id, chat_id, mid))

    async def _voting_view(self, game_id: str) -> tuple[str, dict]:
        pl = await self.players(game_id)
        counts: dict[int, int] = {}
        for p in pl:
            t = p.get("vote_target")
            if t:
                counts[int(t)] = counts.get(int(t), 0) + 1
        lines = [
            "🗳️ مرحله رأی‌گیری آغاز شد!",
            "همه بازیکنان می‌توانند فقط به یک نفر رأی بدهند.",
            f"⏱ مهلت: {VOTE_TTL} ثانیه",
            "",
        ]
        names = {int(p["user_id"]): p.get("display_name") for p in pl}
        if counts:
            for uid, c in sorted(counts.items(), key=lambda x: -x[1]):
                lines.append(f"کاربر {names.get(uid, uid)} {c} رأی دریافت کرد.")
            top = max(counts.values())
            leaders = [names.get(u, u) for u, c in counts.items() if c == top]
            lines.append("")
            lines.append("بیشترین رأی: " + "، ".join(str(x) for x in leaders))
        else:
            lines.append("هنوز رأیی ثبت نشده.")
        rows = []
        for p in pl:
            uid = int(p["user_id"])
            rows.append([(f"👤 {p.get('display_name') or uid}", self.cb(game_id, "vote", str(uid)))])
        return "\n".join(lines), self.kb(rows)

    async def _cast_vote(self, game_id: str, g: dict, uid: int, target: int, cb_id, chat_id, mid) -> None:
        if g.get("phase") != PH_VOTING:
            await self.bot._cb_alert(cb_id, "رأی‌گیری تمام شده.")
            return
        exp = float(g.get("vote_expires_at") or 0)
        if exp and time.time() > exp:
            await self.bot._cb_alert(cb_id, "⏱ زمان رأی‌گیری تمام شد.")
            return
        if target == uid:
            await self.bot._cb_alert(cb_id, "نمی‌توانی به خودت رأی بدهی.")
            return
        row = await self.db.pool.fetchrow(
            "SELECT * FROM spy_players WHERE game_id=$1 AND user_id=$2", game_id, uid
        )
        if not row:
            await self.bot._cb_alert(cb_id, "تو در بازی نیستی.")
            return
        if row.get("vote_target"):
            await self.bot._cb_alert(cb_id, "قبلاً رأی دادی.")
            return
        tgt = await self.db.pool.fetchrow(
            "SELECT user_id FROM spy_players WHERE game_id=$1 AND user_id=$2", game_id, target
        )
        if not tgt:
            await self.bot._cb_alert(cb_id, "هدف نامعتبر.")
            return
        await self.db.pool.execute(
            "UPDATE spy_players SET vote_target=$1 WHERE game_id=$2 AND user_id=$3",
            target, game_id, uid,
        )
        await self.bot._cb_ack(cb_id, "رأی ثبت شد")
        text, markup = await self._voting_view(game_id)
        await self.bot.safe_edit(chat_id, mid, text, markup)
        # all voted?
        left = await self.db.pool.fetchval(
            "SELECT COUNT(*) FROM spy_players WHERE game_id=$1 AND vote_target IS NULL",
            game_id,
        )
        if int(left or 0) == 0:
            await self._finish_vote(game_id, chat_id, mid)

    async def _vote_timeout(self, game_id: str, chat_id: int, mid: int) -> None:
        await asyncio.sleep(VOTE_TTL + 0.5)
        try:
            g = await self.get_game(game_id)
            if g and g.get("phase") == PH_VOTING:
                await self._finish_vote(game_id, chat_id, mid)
        except Exception:
            log.exception("spy vote timeout")

    async def _finish_vote(self, game_id: str, chat_id: int, mid: int) -> None:
        g = await self.get_game(game_id)
        if not g or g.get("phase") != PH_VOTING:
            return
        pl = await self.players(game_id)
        counts: dict[int, int] = {}
        for p in pl:
            t = p.get("vote_target")
            if t:
                counts[int(t)] = counts.get(int(t), 0) + 1
        if not counts:
            await self.bot.safe_edit(chat_id, mid, "هیچ رأیی ثبت نشد. بازی بدون برنده تمام شد.", None)
            await self.db.pool.execute(
                "UPDATE spy_games SET phase=$1 WHERE game_id=$2", PH_ENDED, game_id
            )
            return
        top = max(counts.values())
        leaders = [u for u, c in counts.items() if c == top]
        if len(leaders) > 1:
            # tie: another talk round (fair rule)
            await self.bot.safe_edit(
                chat_id, mid,
                "⚖️ رأی مساوی بین چند نفر!\nطبق قانون بازی، یک دور دیگر گفتگو برگزار می‌شود.",
                None,
            )
            await self.db.pool.execute(
                "UPDATE spy_players SET vote_target=NULL, vote_ask=NULL WHERE game_id=$1", game_id
            )
            await self._start_talk(game_id, chat_id)
            return
        accused = leaders[0]
        accused_p = next(p for p in pl if int(p["user_id"]) == accused)
        is_spy = accused_p.get("role") == "spy"
        word = g.get("secret_word") or "?"
        names = {int(p["user_id"]): p.get("display_name") for p in pl}
        role_lines = []
        for p in pl:
            role_lines.append(
                f"• {p.get('display_name')}: {'🕵️ جاسوس' if p.get('role')=='spy' else '🟢 شهروند'}"
            )
        if is_spy:
            text = (
                "🎉 تبریک!\nتیم شهروندان برنده شدند.\n"
                f"کاربر {names.get(accused)} واقعاً جاسوس بود!\n"
                f"{POINTS_CITIZEN_WIN} امتیاز برای هر شهروند ثبت شد.\n\n"
                f"کلمه اصلی: «{word}»\n\n" + "\n".join(role_lines)
            )
            await self._award(pl, citizen_win=True)
        else:
            text = (
                "❌ متأسفانه اشتباه کردید!\n"
                f"کاربر {names.get(accused)} جاسوس نبود.\n"
                f"تیم جاسوس‌ها برنده شدند.\n"
                f"{POINTS_SPY_WIN} امتیاز برای هر جاسوس ثبت شد.\n\n"
                f"کلمه اصلی: «{word}»\n\n" + "\n".join(role_lines)
            )
            await self._award(pl, citizen_win=False)
        await self.db.pool.execute(
            "UPDATE spy_games SET phase=$1, updated_at=NOW() WHERE game_id=$2",
            PH_ENDED, game_id,
        )
        await self.bot.safe_edit(chat_id, mid, text, None)

    async def _award(self, pl: list[dict], *, citizen_win: bool) -> None:
        for p in pl:
            uid = int(p["user_id"])
            name = (p.get("display_name") or str(uid))[:64]
            role = p.get("role")
            win = (citizen_win and role == "citizen") or ((not citizen_win) and role == "spy")
            pts = POINTS_CITIZEN_WIN if (win and role == "citizen") else (POINTS_SPY_WIN if win else 0)
            await self.db.pool.execute(
                """
                INSERT INTO spy_scores (user_id, display_name, games, wins, losses, points, times_spy, times_citizen, updated_at)
                VALUES ($1,$2,1,$3,$4,$5,$6,$7,NOW())
                ON CONFLICT (user_id) DO UPDATE SET
                  display_name=EXCLUDED.display_name,
                  games=spy_scores.games+1,
                  wins=spy_scores.wins+EXCLUDED.wins,
                  losses=spy_scores.losses+EXCLUDED.losses,
                  points=spy_scores.points+EXCLUDED.points,
                  times_spy=spy_scores.times_spy+EXCLUDED.times_spy,
                  times_citizen=spy_scores.times_citizen+EXCLUDED.times_citizen,
                  updated_at=NOW()
                """,
                uid, name,
                1 if win else 0,
                0 if win else 1,
                pts,
                1 if role == "spy" else 0,
                1 if role == "citizen" else 0,
            )

    async def on_group_text(
        self,
        chat_id: int,
        uid: int,
        text: str,
        is_bot: bool = False,
        display_name: str | None = None,
        message_id: int | None = None,
    ) -> bool:
        """Return True if handled (trigger, cancel, leak, or deleted claim)."""
        if is_bot or not text:
            return False

        if is_spy_cancel(text):
            try:
                n = await self.cancel_all_in_chat(chat_id)
            except Exception:
                log.exception("spy cancel_all")
                n = 0
            if n:
                await self.bot.safe_send(
                    chat_id,
                    f"❌ بازی جاسوس لغو/تمام شد. ({n} بازی)",
                    parse_mode=None,
                    skip_ad=True,
                )
            else:
                await self.bot.safe_send(
                    chat_id,
                    "ℹ️ بازی جاسوس فعالی در این گروه نیست.",
                    parse_mode=None,
                    skip_ad=True,
                )
            return True

        g = await self.active_game(chat_id)
        phase = (g or {}).get("phase")

        # During active play: delete public spy-role spoilers fast
        if g and phase in (PH_LOBBY, PH_REVEAL, PH_TALK, PH_VOTE_ASK, PH_VOTING):
            if is_role_claim_text(text):
                if message_id:
                    try:
                        await self.api.delete_message(int(chat_id), int(message_id))
                    except Exception:
                        log.debug("spy claim delete failed", exc_info=True)
                return True

        if is_spy_trigger(text):
            await self.open_menu(chat_id, uid, (display_name or str(uid))[:40])
            return True

        if not g or phase not in (PH_TALK, PH_VOTE_ASK, PH_REVEAL, PH_VOTING):
            return False
        word = g.get("secret_word")
        if not word:
            return False
        row = await self.db.pool.fetchrow(
            "SELECT role FROM spy_players WHERE game_id=$1 AND user_id=$2",
            g["game_id"], int(uid),
        )
        if not row:
            return False
        if not word_leaked(text, word):
            return False
        role = row.get("role")
        pl = await self.players(g["game_id"])
        names = {int(p["user_id"]): p.get("display_name") for p in pl}
        if role == "spy":
            body = (
                "💣 جاسوس کلمه اصلی را فاش کرد!\n"
                f"بازیکن: {names.get(uid, uid)}\n"
                f"کلمه: «{word}»\n\n🎉 تیم شهروندان برنده شدند."
            )
            await self._award(pl, citizen_win=True)
        else:
            body = (
                "💣 یک شهروند کلمه اصلی را فاش کرد!\n"
                f"بازیکن: {names.get(uid, uid)}\n"
                f"کلمه: «{word}»\n\n🕵️ تیم جاسوس‌ها برنده شدند."
            )
            await self._award(pl, citizen_win=False)
        await self.db.pool.execute(
            "UPDATE spy_games SET phase=$1, updated_at=NOW() WHERE game_id=$2",
            PH_ENDED, g["game_id"],
        )
        await self.bot.safe_send(chat_id, body, parse_mode=None, skip_ad=True)
        return True

