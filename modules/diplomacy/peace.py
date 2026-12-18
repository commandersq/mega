"""Peace proposals and diplomatic treaties; no combat or attack operations."""
from __future__ import annotations
from datetime import datetime, timezone

class PeaceError(Exception):
    pass

class PeaceService:
    def __init__(self,db):
        self.db=db

    async def _owned(self,pid,country):
        row=await self.db.fetchrow("SELECT country_code FROM players WHERE player_id=$1",(pid,))
        if not row or row.get("country_code")!=country:
            raise PeaceError("این کشور متعلق به حساب شما نیست.")

    async def propose(self,pid,from_country,to_country,terms=""):
        await self._owned(pid,from_country)
        a=from_country.upper()
        b=to_country.upper()
        if a==b: raise PeaceError("نمی‌توانید به کشور خودتان پیشنهاد صلح بدهید.")
        target=await self.db.fetchrow("SELECT owner_player_id FROM countries WHERE country_code=$1",(b,))
        if not target: raise PeaceError("کشور مقصد پیدا نشد.")
        if target.get("owner_player_id") is None: raise PeaceError("کشور مقصد هنوز بازیکن ندارد.")
        active=await self.db.fetchrow(
            """SELECT id FROM ww_peace_treaties WHERE status='active'
               AND ((country_a=$1 AND country_b=$2) OR (country_a=$2 AND country_b=$1))""",(a,b))
        if active: raise PeaceError("بین این دو کشور از قبل پیمان صلح فعال وجود دارد.")
        pending=await self.db.fetchrow(
            """SELECT id FROM ww_peace_offers WHERE status='pending'
               AND from_country=$1 AND to_country=$2""",(a,b))
        if pending: raise PeaceError("پیشنهاد صلح معلقی از کشور شما وجود دارد.")
        now=datetime.now(timezone.utc).isoformat()
        row=await self.db.fetchrow(
            """INSERT INTO ww_peace_offers(from_country,to_country,terms,created_at)
               VALUES($1,$2,$3,$4) RETURNING id""",(a,b,(terms or "پیمان صلح و همکاری").strip()[:500],now))
        return f"✅ پیشنهاد صلح #{row['id']} برای کشور {b} ارسال شد."

    async def pending_for(self,country):
        return await self.db.fetch(
            "SELECT * FROM ww_peace_offers WHERE to_country=$1 AND status='pending' ORDER BY id DESC",(country,))

    async def list_treaties(self,country):
        return await self.db.fetch(
            """SELECT * FROM ww_peace_treaties WHERE status='active'
               AND (country_a=$1 OR country_b=$1) ORDER BY id DESC""",(country,))

    async def accept(self,pid,country,offer_id):
        await self._owned(pid,country)
        async with self.db.transaction() as tx:
            offer=await tx.fetchrow("SELECT * FROM ww_peace_offers WHERE id=$1 AND status='pending' FOR UPDATE",(int(offer_id),))
            if not offer: raise PeaceError("پیشنهاد معتبر یا فعال نیست.")
            if offer["to_country"]!=country: raise PeaceError("فقط کشور مقصد می‌تواند پیشنهاد را بپذیرد.")
            now=datetime.now(timezone.utc).isoformat()
            await tx.execute(
                "INSERT INTO ww_peace_treaties(country_a,country_b,terms,signed_at) VALUES($1,$2,$3,$4)",
                (offer["from_country"],offer["to_country"],offer["terms"],now))
            await tx.execute("UPDATE ww_peace_offers SET status='accepted',resolved_at=$1 WHERE id=$2",(now,int(offer_id)))
        return f"🤝 پیمان صلح میان {offer['from_country']} و {offer['to_country']} امضا شد."

    async def reject(self,pid,country,offer_id):
        await self._owned(pid,country)
        offer=await self.db.fetchrow("SELECT * FROM ww_peace_offers WHERE id=$1 AND status='pending'",(int(offer_id),))
        if not offer or offer["to_country"]!=country: raise PeaceError("پیشنهاد پیدا نشد یا دسترسی ندارید.")
        await self.db.execute("UPDATE ww_peace_offers SET status='rejected',resolved_at=$1 WHERE id=$2",(datetime.now(timezone.utc).isoformat(),int(offer_id)))
        return "پیشنهاد صلح رد شد."

    async def break_treaty(self,pid,country,other):
        await self._owned(pid,country)
        other=other.upper()
        row=await self.db.fetchrow(
            """SELECT id FROM ww_peace_treaties WHERE status='active'
               AND ((country_a=$1 AND country_b=$2) OR (country_a=$2 AND country_b=$1))""",(country,other))
        if not row: raise PeaceError("پیمان صلح فعالی با این کشور پیدا نشد.")
        await self.db.execute("UPDATE ww_peace_treaties SET status='ended',ended_at=$1 WHERE id=$2",(datetime.now(timezone.utc).isoformat(),row["id"]))
        return f"پیمان صلح با {other} پایان یافت."
