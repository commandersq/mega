"""Country-to-country aid transfers for treasury and civilian resources."""
from __future__ import annotations

class AidError(Exception):
    pass

class AidService:
    def __init__(self,db):
        self.db=db

    async def _owned(self,pid,country):
        row=await self.db.fetchrow("SELECT country_code FROM players WHERE player_id=$1",(pid,))
        if not row or row.get("country_code")!=country:
            raise AidError("این کشور متعلق به حساب شما نیست.")

    async def money(self,pid,from_country,to_country,amount):
        await self._owned(pid,from_country)
        src=from_country.upper()
        dst=to_country.upper()
        amount=float(amount)
        if src==dst or amount<=0:
            raise AidError("کشور مقصد یا مبلغ نامعتبر است.")
        async with self.db.transaction() as tx:
            rows=await tx.fetch(
                "SELECT country_code,treasury FROM country_economy WHERE country_code=ANY($1::text[]) ORDER BY country_code FOR UPDATE",
                ([src,dst],),
            )
            balances={r["country_code"]:float(r["treasury"]) for r in rows}
            if src not in balances or dst not in balances:
                raise AidError("اقتصاد یکی از کشورها پیدا نشد.")
            if balances[src]<amount:
                raise AidError("خزانه کشور شما کافی نیست.")
            await tx.execute("UPDATE country_economy SET treasury=treasury-$1 WHERE country_code=$2",(amount,src))
            await tx.execute("UPDATE country_economy SET treasury=treasury+$1 WHERE country_code=$2",(amount,dst))
            await tx.execute("UPDATE countries SET treasury=treasury-$1 WHERE country_code=$2",(amount,src))
            await tx.execute("UPDATE countries SET treasury=treasury+$1 WHERE country_code=$2",(amount,dst))
        return f"🤝 کمک مالی {amount:,.0f} از {src} به {dst} ارسال شد."

    async def resource(self,pid,from_country,to_country,item_code,quantity):
        await self._owned(pid,from_country)
        src=from_country.upper()
        dst=to_country.upper()
        item_code=str(item_code).lower()
        quantity=float(quantity)
        allowed={"res_oil","res_gas","res_water","res_power","res_uranium","res_minerals"}
        if item_code not in allowed:
            raise AidError("فقط منابع غیرنظامی قابل انتقال هستند.")
        if src==dst or quantity<=0:
            raise AidError("کشور مقصد یا مقدار نامعتبر است.")
        async with self.db.transaction() as tx:
            row=await tx.fetchrow(
                "SELECT quantity FROM inventory_items WHERE country_code=$1 AND item_code=$2 FOR UPDATE",
                (src,item_code),
            )
            if not row or float(row["quantity"])<quantity:
                raise AidError("موجودی منبع کافی نیست.")
            await tx.execute(
                "UPDATE inventory_items SET quantity=quantity-$1,updated_at=NOW()::text WHERE country_code=$2 AND item_code=$3",
                (quantity,src,item_code),
            )
            await tx.execute(
                """INSERT INTO inventory_items(country_code,item_code,quantity,updated_at)
                   VALUES($1,$2,$3,NOW()::text)
                   ON CONFLICT(country_code,item_code) DO UPDATE
                   SET quantity=inventory_items.quantity+EXCLUDED.quantity,updated_at=EXCLUDED.updated_at""",
                (dst,item_code,quantity),
            )
        return f"🤝 {quantity:,.0f} واحد {item_code} از {src} به {dst} ارسال شد."
