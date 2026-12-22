"""Cross-platform player support tickets."""
from __future__ import annotations
from datetime import datetime, timezone

class TicketError(Exception):
    pass

def _now():
    return datetime.now(timezone.utc).isoformat()

class SupportService:
    def __init__(self,db):
        self.db=db

    async def create(self,pid,platform,external_id,subject,body):
        subject=(subject or "").strip()[:100]
        body=(body or "").strip()[:3000]
        if len(subject)<3 or len(body)<5:
            raise TicketError("موضوع و متن درخواست را کامل‌تر وارد کن.")
        now=_now()
        async with self.db.transaction() as tx:
            row=await tx.fetchrow(
                """INSERT INTO ww_support_tickets(platform,player_id,external_user_id,subject,created_at,updated_at)
                   VALUES($1,$2,$3,$4,$5,$5) RETURNING id""",
                (platform,int(pid),str(external_id),subject,now))
            tid=int(row["id"])
            await tx.execute(
                """INSERT INTO ww_ticket_messages(ticket_id,platform,player_id,sender_role,body,created_at)
                   VALUES($1,$2,$3,'player',$4,$5)""",(tid,platform,int(pid),body,now))
        return f"✅ درخواست پشتیبانی #{tid} ثبت شد."

    async def list_user(self,pid):
        return await self.db.fetch(
            "SELECT id,subject,status,created_at,updated_at FROM ww_support_tickets WHERE player_id=$1 ORDER BY id DESC LIMIT 20",
            (int(pid),))

    async def list_open(self,platform):
        return await self.db.fetch(
            """SELECT id,player_id,external_user_id,subject,status,created_at
               FROM ww_support_tickets WHERE platform=$1 AND status='open' ORDER BY id LIMIT 30""",
            (platform,))

    async def get(self,ticket_id,pid=None,platform=None):
        row=await self.db.fetchrow("SELECT * FROM ww_support_tickets WHERE id=$1",(int(ticket_id),))
        if not row: raise TicketError("درخواست پیدا نشد.")
        if pid is not None and int(row["player_id"])!=int(pid):
            raise TicketError("این درخواست متعلق به حساب شما نیست.")
        if platform is not None and row["platform"]!=platform:
            raise TicketError("این درخواست در پیام‌رسان دیگری ثبت شده است.")
        messages=await self.db.fetch(
            "SELECT sender_role,body,created_at FROM ww_ticket_messages WHERE ticket_id=$1 ORDER BY id",
            (int(ticket_id),))
        return row,messages

    async def reply(self,ticket_id,pid,platform,body,role="player"):
        body=(body or "").strip()[:3000]
        if len(body)<2: raise TicketError("متن پاسخ کوتاه است.")
        row=await self.db.fetchrow("SELECT * FROM ww_support_tickets WHERE id=$1",(int(ticket_id),))
        if not row: raise TicketError("درخواست پیدا نشد.")
        if row["status"]!="open": raise TicketError("این درخواست بسته شده است.")
        if role=="player" and (int(row["player_id"])!=int(pid) or row["platform"]!=platform):
            raise TicketError("دسترسی ندارید.")
        if role=="admin" and row["platform"]!=platform:
            raise TicketError("برای پاسخ به این درخواست باید از ربات همان پیام‌رسان استفاده شود.")
        now=_now()
        await self.db.execute(
            """INSERT INTO ww_ticket_messages(ticket_id,platform,player_id,sender_role,body,created_at)
               VALUES($1,$2,$3,$4,$5,$6)""",
            (int(ticket_id),platform,int(pid),role,body,now))
        await self.db.execute("UPDATE ww_support_tickets SET updated_at=$1 WHERE id=$2",(now,int(ticket_id)))
        return "✅ پاسخ ثبت شد."

    async def close(self,ticket_id,pid,platform,admin=False):
        row=await self.db.fetchrow("SELECT * FROM ww_support_tickets WHERE id=$1",(int(ticket_id),))
        if not row: raise TicketError("درخواست پیدا نشد.")
        if not admin and (int(row["player_id"])!=int(pid) or row["platform"]!=platform):
            raise TicketError("دسترسی ندارید.")
        if admin and row["platform"]!=platform:
            raise TicketError("این درخواست در پیام‌رسان دیگری ثبت شده است.")
        now=_now()
        await self.db.execute("UPDATE ww_support_tickets SET status='closed',closed_at=$1,updated_at=$1 WHERE id=$2",(now,int(ticket_id)))
        return f"درخواست #{ticket_id} بسته شد."
