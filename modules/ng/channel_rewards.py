"""Channel giveaways and raffles published to the main news channel."""
from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime, timezone
from typing import Any, Optional

log = logging.getLogger(__name__)

DEFAULT_CHANNEL = "@wdknews"
ATOM_ITEM = "nuke_bomb"
START_GIVEAWAY_PREFIX = "CGIVE_"
START_RAFFLE_PREFIX = "CRAFF_"

STATUS_ACTIVE = "active"
STATUS_COMPLETED = "completed"
STATUS_CANCELLED = "cancelled"


class ChannelRewardError(Exception):
    pass


class ChannelRewards:
    def __init__(self, game):
        self.g = game
        self.db = game.db
        self._bot_username: str | None = None

    @staticmethod
    def _is_soroush_pid(pid: int) -> bool:
        try:
            from bot.platform_ids import decode_pid, platform_name
            code, _external = decode_pid(int(pid))
            return platform_name(code) == "splus"
        except Exception:
            return False

    async def _soroush_broadcast(self, text: str, kb=None) -> int:
        """Private-only broadcast to Soroush+ players; never uses a group/channel."""
        from bot.platform_ids import decode_pid, platform_name
        bots = getattr(self.g, "_bots_by_platform", {}) or {}
        bot = bots.get("splus") or bots.get("soroush")
        if not bot or not callable(getattr(bot, "send_message", None)):
            log.error("Soroush giveaway/raffle DM skipped: bot unavailable")
            return 0
        try:
            rows = await self.db.fetch("SELECT player_id FROM ng_players")
        except Exception:
            log.exception("Soroush giveaway/raffle recipient lookup")
            return 0
        body = str(text or "")[:3500]
        sent = 0
        for row in rows or []:
            pid = int(row["player_id"])
            try:
                code, external = decode_pid(pid)
                if platform_name(code) != "splus":
                    continue
                chat = int(external)
                if kb is not None:
                    try:
                        await bot.send_message(chat, body, components=kb)
                        sent += 1
                        continue
                    except TypeError:
                        pass
                if kb is not None:
                    try:
                        await bot.send_message(chat, body, reply_markup=kb)
                        sent += 1
                        continue
                    except TypeError:
                        pass
                await bot.send_message(chat, body)
                sent += 1
            except Exception:
                log.exception("Soroush giveaway/raffle DM failed pid=%s", pid)
        return sent

    async def _soroush_player_dm(self, pid: int, text: str) -> bool:
        if not self._is_soroush_pid(pid):
            return False
        try:
            return bool(await self.g.deliver_to_player(int(pid), str(text)[:3500]))
        except Exception:
            log.exception("Soroush reward DM failed pid=%s", pid)
            return False

    def resolve_bot_username(self, bot=None) -> str:
        """Best-effort public username for deep links (ble.ir/<user>)."""
        if self._bot_username:
            return self._bot_username
        candidates = []
        try:
            import config as _cfg
            candidates.append(getattr(_cfg, "BOT_USERNAME", None))
        except Exception:
            pass
        try:
            st = getattr(self.g, "settings", None)
            if st is not None:
                candidates.append(getattr(st, "BOT_USERNAME", None) or getattr(st, "bot_username", None))
                if isinstance(st, dict):
                    candidates.append(st.get("BOT_USERNAME") or st.get("bot_username"))
        except Exception:
            pass
        if bot is not None:
            try:
                u = getattr(bot, "user", None) or getattr(bot, "client_user", None)
                if u is not None:
                    candidates.append(getattr(u, "username", None))
            except Exception:
                pass
        try:
            cached = getattr(self.g, "_bot_username", None)
            candidates.append(cached)
        except Exception:
            pass
        for c in candidates:
            if not c:
                continue
            un = str(c).strip().lstrip("@")
            if un and un.lower() not in ("none", "null"):
                self._bot_username = un
                try:
                    self.g._bot_username = un
                except Exception:
                    pass
                return un
        return ""

    async def resolve_bot_username_async(self, bot=None) -> str:
        un = self.resolve_bot_username(bot)
        if un:
            return un
        if bot is None:
            return ""
        for name in ("get_me", "getMe"):
            fn = getattr(bot, name, None)
            if not callable(fn):
                continue
            try:
                me = fn()
                if hasattr(me, "__await__"):
                    me = await me
                un = getattr(me, "username", None) if me is not None else None
                if not un and isinstance(me, dict):
                    un = me.get("username")
                if un:
                    un = str(un).lstrip("@")
                    self._bot_username = un
                    try:
                        self.g._bot_username = un
                    except Exception:
                        pass
                    return un
            except Exception as e:
                log.warning("get_me for username: %s", e)
        return ""

    def deep_link(self, payload: str, bot=None, username: str | None = None) -> str:
        un = (username or self.resolve_bot_username(bot) or "").lstrip("@")
        payload = str(payload or "").strip().replace(" ", "")
        if not un:
            return f"https://ble.ir/bot?start={payload}"
        return f"https://ble.ir/{un}?start={payload}"

    def giveaway_start_payload(self, gid: int) -> str:
        return f"{START_GIVEAWAY_PREFIX}{int(gid)}"

    def raffle_start_payload(self, rid: int) -> str:
        return f"{START_RAFFLE_PREFIX}{int(rid)}"

    def giveaway_button_row(self, gid: int, bot=None, username: str | None = None):
        url = self.deep_link(self.giveaway_start_payload(gid), bot=bot, username=username)
        return [{"text": "🎁 گرفتن جایزه", "url": url}]

    def raffle_button_row(self, rid: int, bot=None, username: str | None = None):
        url = self.deep_link(self.raffle_start_payload(rid), bot=bot, username=username)
        return [{"text": "🎲 شرکت در قرعه‌کشی", "url": url}]

    async def giveaway_button_row_async(self, gid: int, bot=None):
        un = await self.resolve_bot_username_async(bot)
        return self.giveaway_button_row(gid, bot=bot, username=un)

    async def raffle_button_row_async(self, rid: int, bot=None):
        un = await self.resolve_bot_username_async(bot)
        return self.raffle_button_row(rid, bot=bot, username=un)

    def parse_start_payload(self, payload: str) -> tuple[str, int] | None:
        p = (payload or "").strip()
        if not p:
            return None
        # strip accidental leading /
        if p.startswith("/start"):
            parts = p.split(maxsplit=1)
            p = parts[1].strip() if len(parts) > 1 else ""
        up = p.upper()
        for prefix, kind in (
            (START_GIVEAWAY_PREFIX, "giveaway"),
            ("GIVE_", "giveaway"),
            ("GIVEAWAY_", "giveaway"),
            (START_RAFFLE_PREFIX, "raffle"),
            ("RAFF_", "raffle"),
            ("RAFFLE_", "raffle"),
        ):
            if up.startswith(prefix):
                rest = up[len(prefix):].strip()
                try:
                    return kind, int(rest)
                except Exception:
                    return None
        return None

    async def ensure_schema(self) -> None:
        stmts = [
            """
            CREATE TABLE IF NOT EXISTS ng_channel_giveaways (
                id BIGSERIAL PRIMARY KEY,
                kind TEXT NOT NULL,
                amount DOUBLE PRECISION NOT NULL DEFAULT 0,
                item_code TEXT,
                capacity INTEGER NOT NULL,
                remaining INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                channel_id TEXT,
                message_id TEXT,
                created_by BIGINT NOT NULL,
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ng_channel_giveaway_claims (
                giveaway_id BIGINT NOT NULL,
                player_id BIGINT NOT NULL,
                claimed_at TEXT NOT NULL,
                PRIMARY KEY (giveaway_id, player_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ng_channel_raffles (
                id BIGSERIAL PRIMARY KEY,
                kind TEXT NOT NULL,
                amount DOUBLE PRECISION NOT NULL DEFAULT 0,
                item_code TEXT,
                capacity INTEGER NOT NULL,
                remaining INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                channel_id TEXT,
                message_id TEXT,
                winner_player_id BIGINT,
                winner_name TEXT,
                prize_paid INTEGER NOT NULL DEFAULT 0,
                teaser_sent INTEGER NOT NULL DEFAULT 0,
                result_announced INTEGER NOT NULL DEFAULT 0,
                created_by BIGINT NOT NULL,
                created_at TEXT NOT NULL,
                completed_at TEXT
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS ng_channel_raffle_entries (
                raffle_id BIGINT NOT NULL,
                player_id BIGINT NOT NULL,
                joined_at TEXT NOT NULL,
                PRIMARY KEY (raffle_id, player_id)
            )
            """,
            "CREATE INDEX IF NOT EXISTS idx_cgive_status ON ng_channel_giveaways(status)",
            "CREATE INDEX IF NOT EXISTS idx_craff_status ON ng_channel_raffles(status)",
        ]
        for s in stmts:
            try:
                await self.db.execute(s)
            except Exception:
                try:
                    s2 = s.replace("BIGSERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
                    s2 = s2.replace("BIGINT", "INTEGER")
                    await self.db.execute(s2)
                except Exception:
                    log.exception("channel_rewards schema")

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def prize_label(self, kind: str, amount: float, item_code: str | None = None) -> str:
        kind = (kind or "").lower()
        if kind == "money":
            return f"{int(amount):,} واحد پول خزانه"
        if kind in ("atom", "nuke", "equipment"):
            return f"{int(amount)} بمب اتم"
        return f"{int(amount)} {item_code or kind}"

    def giveaway_text(self, row: dict) -> str:
        n = int(row.get("capacity") or 0)
        rem = int(row.get("remaining") or 0)
        prize = self.prize_label(row.get("kind") or "", float(row.get("amount") or 0), row.get("item_code"))
        status = row.get("status") or STATUS_ACTIVE
        if status != STATUS_ACTIVE or rem <= 0:
            return (
                f"🎁 جایزه {n} نفری توسط مدیریت\n\n"
                f"جایزه: {prize} برای هر نفر!\n\n"
                f"❌ ظرفیت تمام شد."
            )
        return (
            f"🎁 جایزه {n} نفری توسط مدیریت شروع شد!\n\n"
            f"جایزه: {prize} برای هر نفر!\n\n"
            f"برای گرفتن جایزه روی دکمه شیشه‌ای پایین بزن!\n\n"
            f"تعداد ظرفیت باقی‌مانده: {rem} نفر"
        )

    def raffle_text(self, row: dict) -> str:
        n = int(row.get("capacity") or 0)
        rem = int(row.get("remaining") or 0)
        joined = n - rem
        prize = self.prize_label(row.get("kind") or "", float(row.get("amount") or 0), row.get("item_code"))
        status = row.get("status") or STATUS_ACTIVE
        if status != STATUS_ACTIVE:
            return (
                f"🎲 قرعه‌کشی مدیریت\n\n"
                f"جایزه: {prize}\n"
                f"شرکت‌کنندگان: {joined}/{n}\n\n"
                f"این قرعه‌کشی به اتمام رسیده است!"
            )
        return (
            f"🎲 مدیریت یک قرعه‌کشی را شروع کرده است!\n\n"
            f"جایزه: {prize}\n\n"
            f"ظرفیت: {n} ممبر\n"
            f"ثبت‌نام‌شده: {joined}\n"
            f"باقی‌مانده: {rem}\n\n"
            f"مدت: محدود\n\n"
            f"برای شرکت روی دکمه زیر بزن و وارد پیوی ربات شو تا ثبت‌نامت قطعی شود!"
        )


    async def resolve_announce_channel(self, bot, raw: str | None = None, platform: str | None = None) -> str:
        """Prefer per-platform announce channel registered in /owner."""
        if raw and str(raw).strip():
            return await self.resolve_channel(bot, raw)
        plat = str(platform or "").lower().strip() or None
        try:
            if self.g and hasattr(self.g, "get_platform_channel"):
                # try exact platform then common aliases
                candidates = []
                if plat:
                    candidates.append(plat)
                    if plat == "soroush":
                        candidates.append("splus")
                    if plat == "splus":
                        candidates.append("soroush")
                candidates.extend(["bale", "telegram", "splus", "rubika"])
                seen = set()
                for p in candidates:
                    if p in seen:
                        continue
                    seen.add(p)
                    ch = await self.g.get_platform_channel(p, "announce")
                    if ch:
                        return await self.resolve_channel(bot, ch)
        except Exception:
            log.exception("resolve_announce_channel")
        return await self.resolve_channel(bot, DEFAULT_CHANNEL)

    async def resolve_channel(self, bot, raw: str | None = None) -> str:

        cand = (raw or DEFAULT_CHANNEL or "").strip()
        if not cand:
            raise ChannelRewardError("شناسه کانال خالی است.")
        if not cand.startswith("@") and not str(cand).lstrip("-").isdigit():
            if "ble.ir/" in cand or "bale.ai/" in cand:
                part = cand.rstrip("/").split("/")[-1]
                if part and not part.lstrip("-").isdigit():
                    cand = "@" + part.lstrip("@")
            else:
                cand = "@" + cand.lstrip("@")
        if bot is not None:
            for lookup in (cand, cand.lstrip("@")):
                for name in ("get_chat", "getChat"):
                    fn = getattr(bot, name, None)
                    if not callable(fn):
                        continue
                    try:
                        r = fn(lookup)
                        if hasattr(r, "__await__"):
                            r = await r
                        if r is None:
                            continue
                        if isinstance(r, dict):
                            cid = r.get("id") or r.get("chat_id")
                            if cid is not None:
                                return str(cid)
                            un = r.get("username")
                            if un:
                                return "@" + str(un).lstrip("@")
                        cid = getattr(r, "id", None) or getattr(r, "chat_id", None)
                        if cid is not None:
                            return str(cid)
                        un = getattr(r, "username", None)
                        if un:
                            return "@" + str(un).lstrip("@")
                    except Exception as e:
                        log.warning("resolve_channel %s: %s", lookup, e)
        return cand

    def _msg_id(self, msg) -> str | None:
        if msg is None:
            return None
        if isinstance(msg, dict):
            mid = msg.get("message_id") or msg.get("id")
            return str(mid) if mid is not None else None
        mid = getattr(msg, "message_id", None) or getattr(msg, "id", None)
        return str(mid) if mid is not None else None

    async def _next_id(self, table: str) -> int:
        try:
            row = await self.db.fetchrow(f"SELECT COALESCE(MAX(id),0)+1 AS id FROM {table}")
            return int((row or {}).get("id") or 1)
        except Exception:
            return int(datetime.now(timezone.utc).timestamp())

    async def _send_channel(self, bot, channel: str, text: str, kb=None):
        if bot is None:
            raise ChannelRewardError("ربات در دسترس نیست.")
        fn = getattr(bot, "send_message", None)
        if not callable(fn):
            raise ChannelRewardError("ارسال پیام پشتیبانی نمی‌شود.")
        body = str(text)[:3500]
        try:
            if kb is not None:
                return await fn(channel, body, components=kb)
            return await fn(channel, body)
        except TypeError:
            try:
                return await fn(channel, body, reply_markup=kb)
            except Exception as e:
                raise ChannelRewardError(f"ارسال به کانال ناموفق: {e}") from e
        except Exception as e:
            raise ChannelRewardError(f"ارسال به کانال ناموفق: {e}") from e

    async def _edit_channel(self, bot, channel: str, message_id: str, text: str, kb=None) -> bool:
        """python-bale-bot uses bot.edit_message(chat_id, message_id, text, components=...)."""
        if not bot or not channel or not message_id:
            return False
        body = str(text)[:3500]
        mid = int(message_id) if str(message_id).isdigit() else message_id
        fn = getattr(bot, "edit_message", None)
        if callable(fn):
            try:
                if kb is not None:
                    await fn(channel, mid, body, components=kb)
                else:
                    await fn(channel, mid, body)
                return True
            except TypeError:
                try:
                    await fn(chat_id=channel, message_id=mid, text=body, components=kb)
                    return True
                except Exception as e:
                    log.warning("edit_message: %s", e)
            except Exception as e:
                log.warning("edit_message: %s", e)
        return False

    async def _delete_channel_message(self, bot, channel: str, message_id: str) -> bool:
        if not bot or not channel or not message_id:
            return False
        mid = int(message_id) if str(message_id).isdigit() else message_id
        fn = getattr(bot, "delete_message", None)
        if not callable(fn):
            return False
        try:
            await fn(channel, mid)
            return True
        except TypeError:
            try:
                await fn(chat_id=channel, message_id=mid)
                return True
            except Exception as e:
                log.warning("delete_message: %s", e)
        except Exception as e:
            log.warning("delete_message: %s", e)
        return False

    async def refresh_channel_post(
        self,
        bot,
        *,
        channel: str,
        message_id: str | None,
        text: str,
        kb=None,
        table: str | None = None,
        row_id: int | None = None,
        source_message=None,
    ) -> str | None:
        """Priority: 1) Message.edit  2) bot.edit_message  3) delete + resend."""
        body = str(text)[:3500]
        ch = str(channel or "")
        mid = str(message_id) if message_id not in (None, "") else None

        # 1) source Message.edit
        if source_message is not None:
            edit_fn = getattr(source_message, "edit", None)
            if callable(edit_fn):
                try:
                    if kb is not None:
                        await edit_fn(body, components=kb)
                    else:
                        await edit_fn(body)
                    return mid
                except TypeError:
                    try:
                        await edit_fn(body)
                        return mid
                    except Exception as e:
                        log.warning("message.edit: %s", e)
                except Exception as e:
                    log.warning("message.edit: %s", e)

        # 2) bot.edit_message
        if mid and await self._edit_channel(bot, ch, mid, body, kb):
            return mid

        # 3) delete + resend
        if mid:
            deleted = False
            if source_message is not None and callable(getattr(source_message, "delete", None)):
                try:
                    await source_message.delete()
                    deleted = True
                except Exception:
                    pass
            if not deleted:
                await self._delete_channel_message(bot, ch, mid)
        try:
            msg = await self._send_channel(bot, ch, body, kb)
            new_mid = self._msg_id(msg)
            if new_mid and table and row_id is not None:
                try:
                    await self.db.execute(
                        f"UPDATE {table} SET message_id=$1 WHERE id=$2",
                        (str(new_mid), int(row_id)),
                    )
                except Exception:
                    log.exception("persist new message_id")
            return new_mid or mid
        except Exception:
            log.exception("resend channel post")
            return mid

    async def notify_user_dm(self, bot, pid: int, text: str) -> bool:
        """Always try private message so user sees a transaction result."""
        if not bot or not pid:
            return False
        body = str(text)[:3500]
        fn = getattr(bot, "send_message", None)
        if not callable(fn):
            return False
        try:
            await fn(int(pid), body)
            return True
        except Exception as e:
            log.warning("notify_user_dm pid=%s: %s", pid, e)
            return False

    async def player_active_country(self, pid: int) -> str | None:
        """Return country code if player currently owns an active (non-destroyed) country."""
        pid = int(pid)
        code = None
        try:
            if hasattr(self.g, "resolve_country_for_player"):
                code = await self.g.resolve_country_for_player(pid)
        except Exception:
            code = None
        if not code:
            try:
                p = await self.db.fetchrow(
                    "SELECT country_code FROM ng_players WHERE player_id=$1",
                    (pid,),
                )
                code = (p or {}).get("country_code")
            except Exception:
                code = None
        if not code:
            return None
        code = str(code).strip().upper()
        try:
            crow = await self.db.fetchrow(
                "SELECT owner_player_id, is_destroyed FROM ng_countries WHERE country_code=$1",
                (code,),
            )
            if not crow:
                return None
            if int(crow.get("is_destroyed") or 0):
                return None
            own = crow.get("owner_player_id")
            if own is None or int(own) != pid:
                return None
        except Exception:
            return None
        return code

    async def purge_raffle_entries_without_country(self, rid: int, bot=None, kb_factory=None, source_message=None) -> int:
        """Remove entrants who no longer have a country; fix remaining count; refresh channel post."""
        rid = int(rid)
        rows = await self.db.fetch(
            "SELECT player_id FROM ng_channel_raffle_entries WHERE raffle_id=$1",
            (rid,),
        )
        removed = 0
        for r in rows or []:
            pid = int(r["player_id"])
            code = await self.player_active_country(pid)
            if code:
                continue
            await self.db.execute(
                "DELETE FROM ng_channel_raffle_entries WHERE raffle_id=$1 AND player_id=$2",
                (rid, pid),
            )
            removed += 1
        if removed:
            # remaining = capacity - current entries
            row = await self.db.fetchrow("SELECT capacity FROM ng_channel_raffles WHERE id=$1", (rid,))
            cap = int((row or {}).get("capacity") or 0)
            cnt_row = await self.db.fetchrow(
                "SELECT COUNT(*) AS n FROM ng_channel_raffle_entries WHERE raffle_id=$1",
                (rid,),
            )
            joined = int((cnt_row or {}).get("n") or 0)
            rem = max(0, cap - joined)
            await self.db.execute(
                "UPDATE ng_channel_raffles SET remaining=$1 WHERE id=$2 AND status='active'",
                (rem, rid),
            )
            try:
                await self.refresh_channel_message(
                    bot,
                    rid,
                    kind="raffle",
                    kb_factory=kb_factory,
                    source_message=source_message,
                )
            except Exception:
                log.exception("purge raffle refresh")
        return removed

    async def _pay_player(self, pid: int, kind: str, amount: float, item_code: str | None, reason: str) -> None:
        kind = (kind or "").lower()
        amount = float(amount)
        if amount <= 0:
            raise ChannelRewardError("مقدار جایزه نامعتبر است.")
        pid = int(pid)
        code = None
        try:
            code = await self.g.resolve_country_for_player(pid)
        except Exception:
            code = None
        if not code:
            try:
                p = await self.db.fetchrow(
                    "SELECT country_code FROM ng_players WHERE player_id=$1",
                    (pid,),
                )
                code = (p or {}).get("country_code")
            except Exception:
                code = None
        if code:
            code = str(code).strip().upper()
        if kind == "money":
            if not code:
                raise ChannelRewardError(
                    "برای دریافت پول باید کشور فعال داشته باشید. اول از منوی ربات کشور بگیرید."
                )
            if hasattr(self.g, "adjust_treasury"):
                await self.g.adjust_treasury(
                    code, amount, actor=0, reason=str(reason)[:120], allow_negative=False
                )
            else:
                await self.db.execute(
                    "UPDATE ng_countries SET treasury=COALESCE(treasury,0)+$1 WHERE country_code=$2",
                    (amount, code),
                )
            return
        item = (item_code or ATOM_ITEM or "nuke_bomb").strip()
        if not code:
            raise ChannelRewardError(
                "برای دریافت تجهیزات باید کشور فعال داشته باشید. اول از منوی ربات کشور بگیرید."
            )
        if hasattr(self.g, "add_inventory"):
            await self.g.add_inventory(code, item, amount)
        else:
            inv = await self.db.fetchrow(
                "SELECT quantity FROM ng_inventory WHERE country_code=$1 AND item_code=$2",
                (code, item),
            )
            if inv:
                await self.db.execute(
                    "UPDATE ng_inventory SET quantity=COALESCE(quantity,0)+$1 WHERE country_code=$2 AND item_code=$3",
                    (amount, code, item),
                )
            else:
                await self.db.execute(
                    "INSERT INTO ng_inventory (country_code, item_code, quantity) VALUES ($1,$2,$3)",
                    (code, item, amount),
                )
        try:
            if hasattr(self.g, "recalc_income"):
                await self.g.recalc_income(code)
        except Exception:
            pass

    # ---- Giveaways ----
    async def create_giveaway(
        self, owner_pid: int, kind: str, amount: float, capacity: int,
        bot=None, channel: str | None = None, kb_factory=None, platform: str | None = None,
    ) -> dict:
        if not self.g.is_owner(int(owner_pid)):
            raise ChannelRewardError("فقط مالک")
        kind = (kind or "").lower().strip()
        if kind == "equipment":
            kind = "atom"
        if kind not in ("money", "atom"):
            raise ChannelRewardError("نوع جایزه نامعتبر است.")
        amount = float(amount)
        capacity = int(capacity)
        if kind == "atom":
            if amount < 1 or amount > 10 or int(amount) != amount:
                raise ChannelRewardError("تعداد بمب اتم باید عدد صحیح بین ۱ تا ۱۰ باشد.")
            amount = float(int(amount))
        else:
            if amount <= 0 or int(amount) != amount:
                raise ChannelRewardError("مقدار پول باید عدد صحیح مثبت باشد.")
            amount = float(int(amount))
        if capacity < 1:
            raise ChannelRewardError("ظرفیت باید عدد صحیح مثبت باشد.")

        await self.ensure_schema()
        if not platform:
            try:
                from bot.platform_ids import decode_pid, platform_name
                platform = platform_name(decode_pid(int(owner_pid))[0])
            except Exception:
                platform = None
        platform = str(platform or "").strip().lower()
        if platform == "soroush":
            platform = "splus"
        ch = await self.resolve_announce_channel(bot, channel, platform=platform)
        gid = await self._next_id("ng_channel_giveaways")
        now = self._now()
        item = ATOM_ITEM if kind == "atom" else None
        await self.db.execute(
            """
            INSERT INTO ng_channel_giveaways
            (id, kind, amount, item_code, capacity, remaining, status, channel_id, message_id, created_by, created_at)
            VALUES ($1,$2,$3,$4,$5,$5,'active',$6,NULL,$7,$8)
            """,
            (gid, kind, amount, item, capacity, ch, int(owner_pid), now),
        )
        row = await self.db.fetchrow("SELECT * FROM ng_channel_giveaways WHERE id=$1", (gid,))
        text = self.giveaway_text(dict(row))
        if kb_factory:
            kb = kb_factory(gid)
            if hasattr(kb, "__await__"):
                kb = await kb
        else:
            kb = await self._kb_from_rows(await self.giveaway_button_row_async(gid, bot=bot))
        try:
            if platform == "splus":
                sent = await self._soroush_broadcast(text, kb)
                if sent <= 0:
                    raise ChannelRewardError("ارسال خصوصی جایزه برای بازیکنان سروش انجام نشد؛ اتصال ربات سروش و شروع خصوصی کاربران را بررسی کنید.")
            else:
                msg = await self._send_channel(bot, ch, text, kb)
                mid = self._msg_id(msg)
                if mid:
                    await self.db.execute(
                        "UPDATE ng_channel_giveaways SET message_id=$1 WHERE id=$2",
                        (mid, gid),
                    )
                    row = await self.db.fetchrow("SELECT * FROM ng_channel_giveaways WHERE id=$1", (gid,))
        except ChannelRewardError:
            await self.db.execute(
                "UPDATE ng_channel_giveaways SET status='cancelled' WHERE id=$1",
                (gid,),
            )
            raise
        return dict(row)

    async def claim_giveaway(self, pid: int, giveaway_id: int, bot=None, kb_factory=None, source_message=None) -> str:
        await self.ensure_schema()
        pid = int(pid)
        gid = int(giveaway_id)

        async with self.db.transaction() as tx:
            row = await tx.fetchrow("SELECT * FROM ng_channel_giveaways WHERE id=$1", (gid,))
            if not row:
                raise ChannelRewardError("جایزه یافت نشد.")
            if (row.get("status") or "") != STATUS_ACTIVE:
                raise ChannelRewardError("متأسفانه ظرفیت جایزه تمام شده است!")
            rem = int(row.get("remaining") or 0)
            if rem <= 0:
                raise ChannelRewardError("متأسفانه ظرفیت جایزه تمام شده است!")
            exists = await tx.fetchrow(
                "SELECT 1 AS x FROM ng_channel_giveaway_claims WHERE giveaway_id=$1 AND player_id=$2",
                (gid, pid),
            )
            if exists:
                raise ChannelRewardError("شما قبلاً جایزه خود را دریافت کرده‌اید!")
            await tx.execute(
                """
                UPDATE ng_channel_giveaways
                SET remaining = remaining - 1,
                    status = CASE WHEN remaining - 1 <= 0 THEN 'completed' ELSE status END,
                    completed_at = CASE WHEN remaining - 1 <= 0 THEN $1 ELSE completed_at END
                WHERE id=$2 AND remaining > 0 AND status='active'
                """,
                (self._now(), gid),
            )
            check = await tx.fetchrow("SELECT remaining FROM ng_channel_giveaways WHERE id=$1", (gid,))
            if not check or int(check.get("remaining") or 0) >= rem:
                raise ChannelRewardError("متأسفانه ظرفیت جایزه تمام شده است!")
            await tx.execute(
                """
                INSERT INTO ng_channel_giveaway_claims (giveaway_id, player_id, claimed_at)
                VALUES ($1,$2,$3)
                """,
                (gid, pid, self._now()),
            )
            kind = (row.get("kind") or "").lower()
            amount = float(row.get("amount") or 0)
            item = row.get("item_code")

        try:
            await self._pay_player(pid, kind, amount, item, reason=f"channel_giveaway:{gid}")
        except Exception as e:
            try:
                await self.db.execute(
                    "DELETE FROM ng_channel_giveaway_claims WHERE giveaway_id=$1 AND player_id=$2",
                    (gid, pid),
                )
                await self.db.execute(
                    """
                    UPDATE ng_channel_giveaways
                    SET remaining = remaining + 1, status='active', completed_at=NULL
                    WHERE id=$1
                    """,
                    (gid,),
                )
            except Exception:
                log.exception("rollback giveaway claim")
            raise ChannelRewardError(str(e) or "پرداخت جایزه ناموفق بود.") from e

        try:
            row3 = await self.db.fetchrow("SELECT * FROM ng_channel_giveaways WHERE id=$1", (gid,))
            if row3 and not self._is_soroush_pid(int(row3.get("created_by") or 0)):
                kb = None
                if kb_factory:
                    kb = kb_factory(gid)
                    if hasattr(kb, "__await__"):
                        kb = await kb
                else:
                    kb = await self._kb_from_rows(await self.giveaway_button_row_async(gid, bot=bot))
                await self.refresh_channel_post(
                    bot,
                    channel=str(row3.get("channel_id") or ""),
                    message_id=str(row3.get("message_id") or "") or None,
                    text=self.giveaway_text(dict(row3)),
                    kb=kb,
                    table="ng_channel_giveaways",
                    row_id=gid,
                    source_message=source_message,
                )
        except Exception:
            log.exception("giveaway refresh")
        label = self.prize_label(kind, amount, item)
        receipt = f"✅ جایزه شما ثبت و واریز شد.\n🎁 {label}\nاز موجودی کشور/انبار خودت قابل استفاده است."
        if self._is_soroush_pid(pid):
            await self._soroush_player_dm(pid, receipt)
        return receipt

    # ---- Raffles ----
    async def create_raffle(
        self, owner_pid: int, kind: str, amount: float, capacity: int,
        bot=None, channel: str | None = None, item_code: str | None = None,
        kb_factory=None, platform: str | None = None,
    ) -> dict:
        if not self.g.is_owner(int(owner_pid)):
            raise ChannelRewardError("فقط مالک")
        kind = (kind or "").lower().strip()
        if kind == "equipment":
            kind = "atom"
        if kind not in ("money", "atom"):
            raise ChannelRewardError("نوع جایزه نامعتبر است.")
        amount = float(amount)
        capacity = int(capacity)
        if amount <= 0 or int(amount) != amount:
            raise ChannelRewardError("مقدار جایزه باید عدد صحیح مثبت باشد.")
        amount = float(int(amount))
        if capacity < 1:
            raise ChannelRewardError("تعداد شرکت‌کنندگان باید عدد صحیح مثبت باشد.")
        await self.ensure_schema()
        if not platform:
            try:
                from bot.platform_ids import decode_pid, platform_name
                platform = platform_name(decode_pid(int(owner_pid))[0])
            except Exception:
                platform = None
        platform = str(platform or "").strip().lower()
        if platform == "soroush":
            platform = "splus"
        ch = await self.resolve_announce_channel(bot, channel, platform=platform)
        rid = await self._next_id("ng_channel_raffles")
        now = self._now()
        item = item_code or (ATOM_ITEM if kind == "atom" else None)
        await self.db.execute(
            """
            INSERT INTO ng_channel_raffles
            (id, kind, amount, item_code, capacity, remaining, status, channel_id, message_id,
             winner_player_id, prize_paid, teaser_sent, result_announced, created_by, created_at)
            VALUES ($1,$2,$3,$4,$5,$5,'active',$6,NULL,NULL,0,0,0,$7,$8)
            """,
            (rid, kind, amount, item, capacity, ch, int(owner_pid), now),
        )
        row = await self.db.fetchrow("SELECT * FROM ng_channel_raffles WHERE id=$1", (rid,))
        text = self.raffle_text(dict(row))
        if kb_factory:
            kb = kb_factory(rid)
            if hasattr(kb, "__await__"):
                kb = await kb
        else:
            kb = await self._kb_from_rows(await self.raffle_button_row_async(rid, bot=bot))
        try:
            if platform == "splus":
                sent = await self._soroush_broadcast(text, kb)
                if sent <= 0:
                    raise ChannelRewardError("ارسال خصوصی قرعه‌کشی برای بازیکنان سروش انجام نشد؛ اتصال ربات سروش و شروع خصوصی کاربران را بررسی کنید.")
            else:
                msg = await self._send_channel(bot, ch, text, kb)
                mid = self._msg_id(msg)
                if mid:
                    await self.db.execute(
                        "UPDATE ng_channel_raffles SET message_id=$1 WHERE id=$2",
                        (mid, rid),
                    )
                    row = await self.db.fetchrow("SELECT * FROM ng_channel_raffles WHERE id=$1", (rid,))
        except ChannelRewardError:
            await self.db.execute(
                "UPDATE ng_channel_raffles SET status='cancelled' WHERE id=$1",
                (rid,),
            )
            raise
        return dict(row)

    async def join_raffle(self, pid: int, raffle_id: int, bot=None, kb_factory=None, source_message=None) -> str:
        await self.ensure_schema()
        pid = int(pid)
        rid = int(raffle_id)
        code = await self.player_active_country(pid)
        if not code:
            raise ChannelRewardError(
                "برای شرکت در قرعه‌کشی باید کشور فعال داشته باشید.\n"
                "اول از منوی ربات کشور بگیرید، بعد دوباره روی دکمه شرکت بزنید."
            )
        async with self.db.transaction() as tx:
            row = await tx.fetchrow("SELECT * FROM ng_channel_raffles WHERE id=$1", (rid,))
            if not row:
                raise ChannelRewardError("قرعه‌کشی یافت نشد.")
            if (row.get("status") or "") != STATUS_ACTIVE:
                raise ChannelRewardError("این قرعه‌کشی به اتمام رسیده است!")
            rem = int(row.get("remaining") or 0)
            if rem <= 0:
                raise ChannelRewardError("ظرفیت این قرعه‌کشی تکمیل شده است!")
            exists = await tx.fetchrow(
                "SELECT 1 AS x FROM ng_channel_raffle_entries WHERE raffle_id=$1 AND player_id=$2",
                (rid, pid),
            )
            if exists:
                raise ChannelRewardError("شما قبلاً در این قرعه‌کشی شرکت کرده‌اید!")
            await tx.execute(
                """
                UPDATE ng_channel_raffles
                SET remaining = remaining - 1
                WHERE id=$1 AND remaining > 0 AND status='active'
                """,
                (rid,),
            )
            check = await tx.fetchrow("SELECT remaining FROM ng_channel_raffles WHERE id=$1", (rid,))
            if not check or int(check.get("remaining") or 0) >= rem:
                raise ChannelRewardError("ظرفیت این قرعه‌کشی تکمیل شده است!")
            await tx.execute(
                """
                INSERT INTO ng_channel_raffle_entries (raffle_id, player_id, joined_at)
                VALUES ($1,$2,$3)
                """,
                (rid, pid, self._now()),
            )
        try:
            row2 = await self.db.fetchrow("SELECT * FROM ng_channel_raffles WHERE id=$1", (rid,))
            if row2:
                kb = None
                if kb_factory:
                    kb = kb_factory(rid)
                    if hasattr(kb, "__await__"):
                        kb = await kb
                else:
                    kb = await self._kb_from_rows(await self.raffle_button_row_async(rid, bot=bot))
                await self.refresh_channel_post(
                    bot,
                    channel=str(row2.get("channel_id") or ""),
                    message_id=str(row2.get("message_id") or "") or None,
                    text=self.raffle_text(dict(row2)),
                    kb=kb,
                    table="ng_channel_raffles",
                    row_id=rid,
                    source_message=source_message,
                )
        except Exception:
            log.exception("raffle refresh")
        return (
            "✅ ثبت‌نام شما در قرعه‌کشی انجام شد.\n"
            "شما به لیست شرکت‌کنندگان اضافه شدید.\n"
            "صبور باشید تا قرعه‌کشی به اتمام برسد."
        )

    async def list_active_raffles(self) -> list[dict]:
        await self.ensure_schema()
        rows = await self.db.fetch(
            "SELECT * FROM ng_channel_raffles WHERE status='active' ORDER BY id DESC LIMIT 50"
        )
        return [dict(r) for r in (rows or [])]

    async def get_raffle(self, rid: int) -> dict | None:
        await self.ensure_schema()
        row = await self.db.fetchrow("SELECT * FROM ng_channel_raffles WHERE id=$1", (int(rid),))
        return dict(row) if row else None

    async def entry_count(self, rid: int) -> int:
        row = await self.db.fetchrow(
            "SELECT COUNT(*) AS n FROM ng_channel_raffle_entries WHERE raffle_id=$1",
            (int(rid),),
        )
        return int((row or {}).get("n") or 0)

    async def finish_raffle(self, owner_pid: int, raffle_id: int, bot=None, kb_factory=None) -> str:
        if not self.g.is_owner(int(owner_pid)):
            raise ChannelRewardError("فقط مالک")
        await self.ensure_schema()
        rid = int(raffle_id)
        row = await self.db.fetchrow("SELECT * FROM ng_channel_raffles WHERE id=$1", (rid,))
        if not row:
            raise ChannelRewardError("قرعه‌کشی یافت نشد.")
        if (row.get("status") or "") == STATUS_COMPLETED and int(row.get("prize_paid") or 0) == 1:
            return "این قرعه‌کشی قبلاً تمام و پرداخت شده است."

        # Drop entrants who lost their country mid-raffle and refresh channel counts
        try:
            purged = await self.purge_raffle_entries_without_country(
                rid, bot=bot, kb_factory=kb_factory
            )
            if purged:
                log.info("raffle %s purged %s entrants without country", rid, purged)
        except Exception:
            log.exception("purge before finish")

        entries = await self.db.fetch(
            "SELECT player_id FROM ng_channel_raffle_entries WHERE raffle_id=$1",
            (rid,),
        )
        entries = list(entries or [])
        # Extra safety: only keep players who still have a country
        valid = []
        for e in entries:
            pid_e = int(e["player_id"])
            if await self.player_active_country(pid_e):
                valid.append(e)
            else:
                try:
                    await self.db.execute(
                        "DELETE FROM ng_channel_raffle_entries WHERE raffle_id=$1 AND player_id=$2",
                        (rid, pid_e),
                    )
                except Exception:
                    pass
        entries = valid
        now = self._now()

        if not entries:
            await self.db.execute(
                """
                UPDATE ng_channel_raffles
                SET status='completed', remaining=0, completed_at=$1, prize_paid=1, result_announced=1
                WHERE id=$2
                """,
                (now, rid),
            )
            try:
                row2 = await self.get_raffle(rid)
                if row2 and self._is_soroush_pid(int(row2.get("created_by") or 0)):
                    await self._soroush_broadcast(
                        "🎲 قرعه‌کشی به پایان رسید.\n\nمتأسفانه هیچ بازیکنی در این دوره شرکت نکرد؛ بنابراین برنده‌ای انتخاب نشد."
                    )
                elif row2:
                    kb = None
                    if kb_factory:
                        kb = kb_factory(rid)
                        if hasattr(kb, "__await__"):
                            kb = await kb
                    await self.refresh_channel_post(
                        bot,
                        channel=str(row2.get("channel_id") or ""),
                        message_id=str(row2.get("message_id") or "") or None,
                        text=self.raffle_text(row2),
                        kb=kb,
                        table="ng_channel_raffles",
                        row_id=rid,
                    )
            except Exception:
                log.exception("raffle no-entry announcement")
            return "قرعه‌کشی بدون شرکت‌کننده بسته شد. برنده‌ای انتخاب نشد."

        # Choose a winner who still has a country; pay with retries if needed
        winner_pid = row.get("winner_player_id")
        if winner_pid:
            winner_pid = int(winner_pid)
            if not await self.player_active_country(winner_pid):
                winner_pid = None

        pool = [int(e["player_id"]) for e in entries]
        random.shuffle(pool)
        paid = int(row.get("prize_paid") or 0) == 1
        last_err = None

        if paid and winner_pid:
            pass
        else:
            candidates = []
            if winner_pid and winner_pid in pool:
                candidates.append(winner_pid)
            for pid_c in pool:
                if pid_c not in candidates:
                    candidates.append(pid_c)
            winner_pid = None
            for cand in candidates:
                if not await self.player_active_country(cand):
                    try:
                        await self.db.execute(
                            "DELETE FROM ng_channel_raffle_entries WHERE raffle_id=$1 AND player_id=$2",
                            (rid, cand),
                        )
                    except Exception:
                        pass
                    continue
                try:
                    if int(row.get("prize_paid") or 0) != 1:
                        await self._pay_player(
                            int(cand),
                            row.get("kind") or "money",
                            float(row.get("amount") or 0),
                            row.get("item_code"),
                            reason=f"channel_raffle:{rid}",
                        )
                        await self.db.execute(
                            "UPDATE ng_channel_raffles SET prize_paid=1 WHERE id=$1",
                            (rid,),
                        )
                    winner_pid = int(cand)
                    paid = True
                    break
                except Exception as e:
                    last_err = e
                    log.exception("raffle pay candidate %s", cand)
                    continue
            if not winner_pid:
                # refresh counts after removals
                try:
                    await self.purge_raffle_entries_without_country(rid, bot=bot, kb_factory=kb_factory)
                except Exception:
                    pass
                msg = "هیچ شرکت‌کننده واجد شرایط (دارای کشور فعال) برای پرداخت جایزه باقی نماند."
                if last_err:
                    msg += f" آخرین خطا: {last_err}"
                raise ChannelRewardError(msg)

            await self.db.execute(
                """
                UPDATE ng_channel_raffles
                SET winner_player_id=$1, status='completed', remaining=0, completed_at=$2
                WHERE id=$3
                """,
                (int(winner_pid), now, rid),
            )
            row = await self.db.fetchrow("SELECT * FROM ng_channel_raffles WHERE id=$1", (rid,))

        winner_name = await self._display_name(int(winner_pid))
        await self.db.execute(
            "UPDATE ng_channel_raffles SET winner_name=$1 WHERE id=$2",
            (winner_name, rid),
        )

        ch = str(row.get("channel_id") or DEFAULT_CHANNEL)
        prize = self.prize_label(row.get("kind") or "", float(row.get("amount") or 0), row.get("item_code"))
        row_now = await self.get_raffle(rid) or dict(row)

        if int(row_now.get("result_announced") or 0) != 1:
            try:
                final = (
                    f"🏆 آقای/خانم «{winner_name}»\n\n"
                    f"🎉 برنده خوش‌شانس این دور از قرعه‌کشی ما بودند!\n"
                    f"🎁 جایزه: {prize}\n\n"
                    f"امیدواریم دفعات بعدی شما برنده باشید! 🍀\n"
                    f"قرعه‌کشی به پایان رسید."
                )
                if self._is_soroush_pid(int(row.get("created_by") or 0)):
                    sent = await self._soroush_broadcast(final)
                    if sent <= 0:
                        raise ChannelRewardError("ارسال نتیجه قرعه‌کشی به پیوی بازیکنان سروش ناموفق بود.")
                    await self._soroush_player_dm(
                        int(winner_pid),
                        f"🏆 تبریک! شما برنده قرعه‌کشی شدید.\n🎁 جایزه: {prize}\nبه حساب کشورتان واریز شد.",
                    )
                else:
                    if int(row_now.get("teaser_sent") or 0) != 1:
                        await self._send_channel(
                            bot, ch, "🎯 آماده‌اید ببینیم برنده خوش‌شانس این دور از قرعه‌کشی کیه؟ 🎲✨"
                        )
                        await self.db.execute(
                            "UPDATE ng_channel_raffles SET teaser_sent=1 WHERE id=$1", (rid,)
                        )
                        await asyncio.sleep(3)
                        await self._send_channel(bot, ch, "3️⃣")
                        await asyncio.sleep(1)
                        await self._send_channel(bot, ch, "2️⃣")
                        await asyncio.sleep(2)
                        await self._send_channel(bot, ch, "1️⃣")
                        await asyncio.sleep(3)
                        await self._send_channel(bot, ch, "🔥🔥🔥")
                        await asyncio.sleep(5)
                    await self._send_channel(bot, ch, final)
                    await self.notify_user_dm(
                        bot,
                        int(winner_pid),
                        f"🏆 تبریک! شما برنده قرعه‌کشی شدید.\n🎁 جایزه: {prize}\nبه حساب کشورتان واریز شد.",
                    )
                await self.db.execute(
                    "UPDATE ng_channel_raffles SET result_announced=1 WHERE id=$1", (rid,)
                )
            except Exception as e:
                log.warning("raffle announce: %s", e)

        try:
            row2 = await self.get_raffle(rid)
            if row2 and not self._is_soroush_pid(int(row2.get("created_by") or 0)):
                kb = None
                if kb_factory:
                    kb = kb_factory(rid)
                    if hasattr(kb, "__await__"):
                        kb = await kb
                await self.refresh_channel_post(
                    bot,
                    channel=str(row2.get("channel_id") or ""),
                    message_id=str(row2.get("message_id") or "") or None,
                    text=self.raffle_text(row2),
                    kb=kb,
                    table="ng_channel_raffles",
                    row_id=rid,
                )
        except Exception:
            pass

        return f"✅ قرعه‌کشی تمام شد. برنده: {winner_name} — {prize}"

    async def _display_name(self, pid: int) -> str:
        try:
            p = await self.db.fetchrow(
                "SELECT username, display_name FROM ng_players WHERE player_id=$1",
                (int(pid),),
            )
            if p:
                name = (p.get("display_name") or "").strip()
                if name:
                    return name
                un = (p.get("username") or "").strip().lstrip("@")
                if un:
                    return un
        except Exception:
            pass
        return "بازیکن"
