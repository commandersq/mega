"""Country alliances with shared treasury; no external group or combat hooks."""
from __future__ import annotations

from datetime import datetime, timezone

BASE_CREATE_COST = 2_000_000
COST_PER_EXTRA_MEMBER = 200_000
COST_PER_100M_TREASURY = 150_000
RENAME_COST = 5_000_000
MIN_MEMBERS = 2
MAX_MEMBERS = 20
MIN_TREASURY_CAP = 50_000_000
MAX_TREASURY_CAP = 5_000_000_000

class AllianceError(Exception):
    pass

class AllianceService:
    def __init__(self, db):
        self.db = db

    async def member_of(self, country):
        return await self.db.fetchrow(
            """SELECT m.*,a.name,a.status,a.founder_country,a.founder_player_id,
                      a.max_members,a.treasury,a.treasury_cap
               FROM ww_alliance_members m JOIN ww_alliances a ON a.id=m.alliance_id
               WHERE m.country_code=$1 AND a.status='active'""",
            (country,),
        )

    async def get(self, alliance_id):
        return await self.db.fetchrow("SELECT * FROM ww_alliances WHERE id=$1",(int(alliance_id),))

    async def members(self, alliance_id):
        return await self.db.fetch(
            """SELECT m.country_code,m.player_id,m.role,m.joined_at,c.name_fa,c.flag
               FROM ww_alliance_members m LEFT JOIN countries c ON c.country_code=m.country_code
               WHERE m.alliance_id=$1 ORDER BY m.joined_at""",
            (int(alliance_id),),
        )

    async def list_active(self):
        return await self.db.fetch(
            """SELECT a.*,COUNT(m.country_code) AS member_count
               FROM ww_alliances a LEFT JOIN ww_alliance_members m ON m.alliance_id=a.id
               WHERE a.status='active' GROUP BY a.id ORDER BY a.id"""
        )

    async def _owned_country(self,pid,country):
        row=await self.db.fetchrow("SELECT country_code FROM players WHERE player_id=$1",(pid,))
        if not row or row.get("country_code")!=country:
            raise AllianceError("این کشور متعلق به حساب شما نیست.")
        return row

    async def _txlog(self,tx,aid,kind,amount,pid,country,note):
        await tx.execute(
            """INSERT INTO ww_alliance_transactions(alliance_id,kind,amount,actor_player_id,country_code,note,created_at)
               VALUES($1,$2,$3,$4,$5,$6,$7)""",
            (aid,kind,float(amount),pid,country,note,datetime.now(timezone.utc).isoformat()),
        )

    async def create(self,pid,country,name,max_members=20,treasury_cap=100_000_000):
        await self._owned_country(pid,country)
        name=(name or "").strip()[:40]
        if len(name)<3: raise AllianceError("نام اتحاد باید حداقل ۳ حرف باشد.")
        max_members=max(MIN_MEMBERS,min(MAX_MEMBERS,int(max_members)))
        treasury_cap=max(MIN_TREASURY_CAP,min(MAX_TREASURY_CAP,float(treasury_cap)))
        cost=min(7_000_000,BASE_CREATE_COST+max(0,max_members-2)*COST_PER_EXTRA_MEMBER+
                 int(max(0,treasury_cap-100_000_000)/100_000_000*COST_PER_100M_TREASURY))
        if await self.member_of(country): raise AllianceError("کشور شما عضو یک اتحاد است.")
        now=datetime.now(timezone.utc).isoformat()
        async with self.db.transaction() as tx:
            eco=await tx.fetchrow("SELECT treasury FROM country_economy WHERE country_code=$1 FOR UPDATE",(country,))
            if not eco or float(eco["treasury"])<cost: raise AllianceError(f"خزانه کافی نیست؛ هزینه تأسیس {cost:,} است.")
            await tx.execute("UPDATE country_economy SET treasury=treasury-$1 WHERE country_code=$2",(cost,country))
            await tx.execute("UPDATE countries SET treasury=treasury-$1 WHERE country_code=$2",(cost,country))
            row=await tx.fetchrow(
                """INSERT INTO ww_alliances(name,founder_country,founder_player_id,max_members,treasury_cap,created_at)
                   VALUES($1,$2,$3,$4,$5,$6) RETURNING id""",
                (name,country,pid,max_members,treasury_cap,now),
            )
            aid=int(row["id"])
            await tx.execute(
                "INSERT INTO ww_alliance_members(alliance_id,country_code,player_id,role,joined_at) VALUES($1,$2,$3,'founder',$4)",
                (aid,country,pid,now),
            )
            await self._txlog(tx,aid,"create",cost,pid,country,"تأسیس اتحاد")
        return f"✅ اتحاد «{name}» ساخته شد. شناسه: #{aid} | هزینه: {cost:,} | ظرفیت: {max_members}"

    async def join(self,pid,country,alliance_id):
        await self._owned_country(pid,country)
        a=await self.get(alliance_id)
        if not a or a["status"]!="active": raise AllianceError("اتحاد فعال نیست.")
        if await self.member_of(country): raise AllianceError("کشور شما عضو اتحاد دیگری است.")
        members=await self.members(alliance_id)
        if len(members)>=int(a["max_members"]): raise AllianceError("ظرفیت اتحاد پر است.")
        now=datetime.now(timezone.utc).isoformat()
        try:
            await self.db.execute(
                "INSERT INTO ww_alliance_members(alliance_id,country_code,player_id,role,joined_at) VALUES($1,$2,$3,'member',$4)",
                (int(alliance_id),country,pid,now),
            )
        except Exception as exc:
            raise AllianceError("عضویت انجام نشد؛ کشور یا حساب ممکن است عضو اتحاد دیگری باشد.") from exc
        return f"✅ کشور شما به اتحاد «{a['name']}» پیوست."

    async def leave(self,pid,country):
        m=await self.member_of(country)
        if not m: raise AllianceError("عضو اتحادی نیستید.")
        if int(m["player_id"])!=int(pid): raise AllianceError("دسترسی ندارید.")
        if m["role"]=="founder": raise AllianceError("بنیان‌گذار باید اتحاد را منحل کند.")
        await self.db.execute("DELETE FROM ww_alliance_members WHERE alliance_id=$1 AND country_code=$2",(m["alliance_id"],country))
        return f"✅ از اتحاد «{m['name']}» خارج شدید."

    async def kick(self,pid,country,target):
        founder=await self.member_of(country)
        if not founder or founder["role"]!="founder" or int(founder["player_id"])!=int(pid):
            raise AllianceError("فقط بنیان‌گذار می‌تواند عضو اخراج کند.")
        if target==country: raise AllianceError("نمی‌توانید کشور خودتان را اخراج کنید.")
        result=await self.db.execute(
            "DELETE FROM ww_alliance_members WHERE alliance_id=$1 AND country_code=$2",
            (founder["alliance_id"],target),
        )
        if result.endswith(" 0"): raise AllianceError("این کشور عضو اتحاد نیست.")
        return f"✅ کشور {target} از اتحاد خارج شد."

    async def deposit(self,pid,country,amount):
        amount=float(amount)
        if amount<=0: raise AllianceError("مبلغ نامعتبر است.")
        m=await self.member_of(country)
        if not m or int(m["player_id"])!=int(pid): raise AllianceError("عضو اتحاد نیستید.")
        async with self.db.transaction() as tx:
            eco=await tx.fetchrow("SELECT treasury FROM country_economy WHERE country_code=$1 FOR UPDATE",(country,))
            alliance=await tx.fetchrow("SELECT treasury,treasury_cap FROM ww_alliances WHERE id=$1 FOR UPDATE",(m["alliance_id"],))
            if not eco or float(eco["treasury"])<amount: raise AllianceError("خزانه کشور کافی نیست.")
            if float(alliance["treasury"])+amount>float(alliance["treasury_cap"]): raise AllianceError("ظرفیت خزانه اتحاد پر است.")
            await tx.execute("UPDATE country_economy SET treasury=treasury-$1 WHERE country_code=$2",(amount,country))
            await tx.execute("UPDATE countries SET treasury=treasury-$1 WHERE country_code=$2",(amount,country))
            await tx.execute("UPDATE ww_alliances SET treasury=treasury+$1 WHERE id=$2",(amount,m["alliance_id"]))
            await self._txlog(tx,m["alliance_id"],"deposit",amount,pid,country,"واریز")
        return f"✅ {amount:,.0f} به خزانه اتحاد واریز شد."

    async def withdraw(self,pid,country,amount):
        amount=float(amount)
        m=await self.member_of(country)
        if not m or m["role"]!="founder" or int(m["player_id"])!=int(pid): raise AllianceError("فقط بنیان‌گذار.")
        if amount<=0: raise AllianceError("مبلغ نامعتبر است.")
        async with self.db.transaction() as tx:
            a=await tx.fetchrow("SELECT treasury FROM ww_alliances WHERE id=$1 FOR UPDATE",(m["alliance_id"],))
            if float(a["treasury"])<amount: raise AllianceError("خزانه اتحاد کافی نیست.")
            await tx.execute("UPDATE ww_alliances SET treasury=treasury-$1 WHERE id=$2",(amount,m["alliance_id"]))
            await tx.execute("UPDATE country_economy SET treasury=treasury+$1 WHERE country_code=$2",(amount,country))
            await tx.execute("UPDATE countries SET treasury=treasury+$1 WHERE country_code=$2",(amount,country))
            await self._txlog(tx,m["alliance_id"],"withdraw",amount,pid,country,"برداشت")
        return f"✅ {amount:,.0f} از خزانه اتحاد برداشت شد."

    async def pay_member(self,pid,country,target,amount):
        amount=float(amount)
        m=await self.member_of(country)
        if not m or m["role"]!="founder" or int(m["player_id"])!=int(pid): raise AllianceError("فقط بنیان‌گذار.")
        if amount<=0: raise AllianceError("مبلغ نامعتبر است.")
        async with self.db.transaction() as tx:
            member=await tx.fetchrow("SELECT country_code FROM ww_alliance_members WHERE alliance_id=$1 AND country_code=$2",(m["alliance_id"],target))
            a=await tx.fetchrow("SELECT treasury FROM ww_alliances WHERE id=$1 FOR UPDATE",(m["alliance_id"],))
            if not member: raise AllianceError("کشور مقصد عضو اتحاد نیست.")
            if float(a["treasury"])<amount: raise AllianceError("خزانه اتحاد کافی نیست.")
            await tx.execute("UPDATE ww_alliances SET treasury=treasury-$1 WHERE id=$2",(amount,m["alliance_id"]))
            await tx.execute("UPDATE country_economy SET treasury=treasury+$1 WHERE country_code=$2",(amount,target))
            await tx.execute("UPDATE countries SET treasury=treasury+$1 WHERE country_code=$2",(amount,target))
            await self._txlog(tx,m["alliance_id"],"pay_member",amount,pid,target,"پرداخت به عضو")
        return f"✅ {amount:,.0f} به کشور {target} پرداخت شد."

    async def equal_split(self,pid,country):
        m=await self.member_of(country)
        if not m or m["role"]!="founder" or int(m["player_id"])!=int(pid): raise AllianceError("فقط بنیان‌گذار.")
        members=await self.members(m["alliance_id"])
        async with self.db.transaction() as tx:
            a=await tx.fetchrow("SELECT treasury FROM ww_alliances WHERE id=$1 FOR UPDATE",(m["alliance_id"],))
            total=float(a["treasury"])
            each=total//len(members) if members else 0
            if each<=0: raise AllianceError("خزانه برای تقسیم کافی نیست.")
            for member in members:
                await tx.execute("UPDATE country_economy SET treasury=treasury+$1 WHERE country_code=$2",(each,member["country_code"]))
                await tx.execute("UPDATE countries SET treasury=treasury+$1 WHERE country_code=$2",(each,member["country_code"]))
            await tx.execute("UPDATE ww_alliances SET treasury=treasury-$1 WHERE id=$2",(each*len(members),m["alliance_id"]))
            await self._txlog(tx,m["alliance_id"],"equal_split",each*len(members),pid,country,"تقسیم مساوی")
        return f"✅ سهم هر کشور: {each:,.0f}"

    async def rename(self,pid,country,new_name):
        name=(new_name or "").strip()[:40]
        if len(name)<3: raise AllianceError("نام کوتاه است.")
        m=await self.member_of(country)
        if not m or m["role"]!="founder" or int(m["player_id"])!=int(pid): raise AllianceError("فقط بنیان‌گذار.")
        async with self.db.transaction() as tx:
            eco=await tx.fetchrow("SELECT treasury FROM country_economy WHERE country_code=$1 FOR UPDATE",(country,))
            if float(eco["treasury"])<RENAME_COST: raise AllianceError(f"هزینه تغییر نام {RENAME_COST:,} است.")
            await tx.execute("UPDATE country_economy SET treasury=treasury-$1 WHERE country_code=$2",(RENAME_COST,country))
            await tx.execute("UPDATE countries SET treasury=treasury-$1 WHERE country_code=$2",(RENAME_COST,country))
            await tx.execute("UPDATE ww_alliances SET name=$1 WHERE id=$2",(name,m["alliance_id"]))
            await self._txlog(tx,m["alliance_id"],"rename",RENAME_COST,pid,country,"تغییر نام")
        return f"✅ نام اتحاد به «{name}» تغییر کرد."

    async def expand_members(self,pid,country,new_limit):
        m=await self.member_of(country)
        if not m or m["role"]!="founder" or int(m["player_id"])!=int(pid):
            raise AllianceError("فقط بنیان‌گذار.")
        new_limit=max(MIN_MEMBERS,min(MAX_MEMBERS,int(new_limit)))
        old=int(m["max_members"])
        if new_limit<=old:
            raise AllianceError("ظرفیت جدید باید بیشتر از ظرفیت فعلی باشد.")
        cost=(new_limit-old)*COST_PER_EXTRA_MEMBER
        async with self.db.transaction() as tx:
            eco=await tx.fetchrow("SELECT treasury FROM country_economy WHERE country_code=$1 FOR UPDATE",(country,))
            if float(eco["treasury"])<cost:
                raise AllianceError(f"خزانه کشور کافی نیست؛ هزینه {cost:,} است.")
            await tx.execute("UPDATE country_economy SET treasury=treasury-$1 WHERE country_code=$2",(cost,country))
            await tx.execute("UPDATE countries SET treasury=treasury-$1 WHERE country_code=$2",(cost,country))
            await tx.execute("UPDATE ww_alliances SET max_members=$1 WHERE id=$2",(new_limit,m["alliance_id"]))
            await self._txlog(tx,m["alliance_id"],"expand_members",cost,pid,country,f"ظرفیت {old} به {new_limit}")
        return f"✅ ظرفیت اتحاد به {new_limit} عضو افزایش یافت؛ هزینه: {cost:,}"

    async def expand_treasury(self,pid,country,new_cap):
        m=await self.member_of(country)
        if not m or m["role"]!="founder" or int(m["player_id"])!=int(pid):
            raise AllianceError("فقط بنیان‌گذار.")
        new_cap=max(MIN_TREASURY_CAP,min(MAX_TREASURY_CAP,float(new_cap)))
        old=float(m["treasury_cap"])
        if new_cap<=old:
            raise AllianceError("سقف جدید باید از سقف فعلی بیشتر باشد.")
        cost=int(((new_cap-old)/100_000_000.0)*COST_PER_100M_TREASURY)
        async with self.db.transaction() as tx:
            eco=await tx.fetchrow("SELECT treasury FROM country_economy WHERE country_code=$1 FOR UPDATE",(country,))
            if float(eco["treasury"])<cost:
                raise AllianceError(f"خزانه کشور کافی نیست؛ هزینه {cost:,} است.")
            await tx.execute("UPDATE country_economy SET treasury=treasury-$1 WHERE country_code=$2",(cost,country))
            await tx.execute("UPDATE countries SET treasury=treasury-$1 WHERE country_code=$2",(cost,country))
            await tx.execute("UPDATE ww_alliances SET treasury_cap=$1 WHERE id=$2",(new_cap,m["alliance_id"]))
            await self._txlog(tx,m["alliance_id"],"expand_treasury",cost,pid,country,f"سقف {old:.0f} به {new_cap:.0f}")
        return f"✅ سقف خزانه اتحاد به {new_cap:,.0f} افزایش یافت؛ هزینه: {cost:,}"

    async def dissolve(self,pid,country):
        m=await self.member_of(country)
        if not m or m["role"]!="founder" or int(m["player_id"])!=int(pid): raise AllianceError("فقط بنیان‌گذار.")
        async with self.db.transaction() as tx:
            a=await tx.fetchrow("SELECT treasury FROM ww_alliances WHERE id=$1 FOR UPDATE",(m["alliance_id"],))
            amount=float(a["treasury"])
            await tx.execute("UPDATE country_economy SET treasury=treasury+$1 WHERE country_code=$2",(amount,country))
            await tx.execute("UPDATE countries SET treasury=treasury+$1 WHERE country_code=$2",(amount,country))
            await tx.execute("UPDATE ww_alliances SET status='dissolved',dissolved_at=$1,treasury=0 WHERE id=$2",(datetime.now(timezone.utc).isoformat(),m["alliance_id"]))
            await tx.execute("DELETE FROM ww_alliance_members WHERE alliance_id=$1",(m["alliance_id"],))
        return "✅ اتحاد منحل شد و موجودی خزانه آن به کشور بنیان‌گذار برگشت."
