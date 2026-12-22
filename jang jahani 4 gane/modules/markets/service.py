"""Safe economy store: infrastructure and resources only."""
from __future__ import annotations

import json
from datetime import datetime, timezone

CATALOG = [
    {"item_code":"bld_refinery","category":"infra","name_fa":"پالایشگاه نفت","description_fa":"تولید منابع انرژی در چرخه بازی","unit_price":50000,"max_per_order":3},
    {"item_code":"bld_power","category":"infra","name_fa":"نیروگاه","description_fa":"تولید برق در هر چرخه بازی","unit_price":35000,"max_per_order":5},
    {"item_code":"bld_uranium_plant","category":"infra","name_fa":"تأسیسات انرژی هسته‌ای صلح‌آمیز","description_fa":"تولید و مدیریت انرژی غیرنظامی","unit_price":80000,"max_per_order":2},
    {"item_code":"bld_warehouse","category":"infra","name_fa":"انبار مرکزی منابع","description_fa":"زیرساخت نگهداری منابع","unit_price":12000,"max_per_order":5},
    {"item_code":"res_oil","category":"resource","name_fa":"نفت خام","description_fa":"منبع انرژی و صادرات","unit_price":50,"max_per_order":500},
    {"item_code":"res_gas","category":"resource","name_fa":"گاز طبیعی","description_fa":"منبع انرژی","unit_price":30,"max_per_order":500},
    {"item_code":"res_water","category":"resource","name_fa":"آب","description_fa":"منبع حیاتی","unit_price":10,"max_per_order":1000},
    {"item_code":"res_power","category":"resource","name_fa":"برق","description_fa":"انرژی مصرفی کشور","unit_price":20,"max_per_order":1000},
    {"item_code":"res_uranium","category":"resource","name_fa":"اورانیوم (کاربرد صلح‌آمیز)","description_fa":"منبع تأسیسات انرژی غیرنظامی","unit_price":200,"max_per_order":100},
    {"item_code":"res_minerals","category":"resource","name_fa":"مواد معدنی","description_fa":"ورودی صنعت و زیرساخت","unit_price":25,"max_per_order":500},
]
CATEGORY_FA = {
    "defense":"پدافند (خیالی و بازی)",
    "ground":"نیروی زمینی (خیالی و بازی)",
    "air":"تجهیزات هوایی (خیالی و بازی)",
    "sea":"تجهیزات دریایی (خیالی و بازی)",
    "infra":"زیرساخت‌ها و انرژی (خیالی و بازی)",
    "resource":"منابع و تجهیزات صنعتی (خیالی و بازی)",
}
LIMITED_CATEGORIES = {"defense","ground","air","sea"}
BUILDING_OUTPUT = {
    "bld_refinery":("res_oil",25),
    "bld_power":("res_power",40),
    "bld_uranium_plant":("res_uranium",5),
}

class MarketError(Exception):
    pass

class MarketService:
    def __init__(self, db, world=None):
        self.db=db
        self.world=world
        self.items={x["item_code"]:x for x in CATALOG}

    async def ensure_seed(self):
        for item in CATALOG:
            await self.db.execute(
                """INSERT INTO shop_catalog(item_code,category,name_fa,description_fa,unit_price,max_per_order)
                   VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT(item_code) DO NOTHING""",
                (item["item_code"],item["category"],item["name_fa"],item["description_fa"],item["unit_price"],item["max_per_order"]),
            )
        countries=await self.db.fetch("SELECT country_code FROM countries")
        for country in countries:
            for code,qty in (("res_oil",100),("res_gas",80),("res_water",200),("res_power",150),("res_minerals",50)):
                await self.db.execute(
                    """INSERT INTO inventory_items(country_code,item_code,quantity,updated_at)
                       VALUES($1,$2,$3,NOW()::text) ON CONFLICT(country_code,item_code) DO NOTHING""",
                    (country["country_code"],code,qty),
                )

    async def categories(self):
        return list(CATEGORY_FA.items())

    async def list_category(self, category):
        if category in LIMITED_CATEGORIES:
            return None
        return [x for x in CATALOG if x["category"]==category]

    async def cart_add(self, player_id, item_code, quantity):
        item=self.items.get(item_code)
        if not item:
            raise MarketError("کالا یافت نشد یا این دسته محدود است.")
        q=float(quantity)
        if q<=0:
            raise MarketError("تعداد باید بیشتر از صفر باشد.")
        q=min(float(item["max_per_order"]),q)
        row=await self.db.fetchrow("SELECT quantity FROM cart_items WHERE player_id=$1 AND item_code=$2",(player_id,item_code))
        total=min(float(item["max_per_order"]),q+(float(row["quantity"]) if row else 0))
        await self.db.execute(
            """INSERT INTO cart_items(player_id,item_code,quantity,updated_at)
               VALUES($1,$2,$3,NOW()::text)
               ON CONFLICT(player_id,item_code) DO UPDATE SET quantity=EXCLUDED.quantity,updated_at=EXCLUDED.updated_at""",
            (player_id,item_code,total),
        )
        return f"✅ {item['name_fa']} × {int(total)} در سبد قرار گرفت."

    async def cart_view(self, player_id):
        rows=await self.db.fetch("SELECT * FROM cart_items WHERE player_id=$1 ORDER BY item_code",(player_id,))
        lines=["🛒 سبد خرید",""]
        total=0.0
        items=[]
        for row in rows:
            item=self.items.get(row["item_code"])
            if not item:
                continue
            q=float(row["quantity"])
            line=q*float(item["unit_price"])
            total+=line
            items.append({**item,"quantity":q,"line_total":line})
            lines.append(f"• {item['name_fa']} × {int(q)} = {int(line):,}")
        if not items:
            lines.append("سبد خالی است.")
        lines.extend(["",f"جمع: {int(total):,}"])
        return "\n".join(lines),total,items

    async def checkout(self, player_id, country_code):
        _,total,items=await self.cart_view(player_id)
        if not items:
            raise MarketError("سبد خرید خالی است.")
        async with self.db.transaction() as tx:
            eco=await tx.fetchrow("SELECT treasury FROM country_economy WHERE country_code=$1 FOR UPDATE",(country_code,))
            if not eco:
                raise MarketError("اقتصاد کشور پیدا نشد.")
            treasury=float(eco["treasury"] or 0)
            if treasury<total:
                raise MarketError("موجودی خزانه برای خرید کافی نیست.")
            new_balance=treasury-total
            await tx.execute("UPDATE country_economy SET treasury=$1 WHERE country_code=$2",(new_balance,country_code))
            await tx.execute("UPDATE countries SET treasury=$1 WHERE country_code=$2",(new_balance,country_code))
            now=datetime.now(timezone.utc).isoformat()
            for item in items:
                q=float(item["quantity"])
                await tx.execute(
                    """INSERT INTO inventory_items(country_code,item_code,quantity,updated_at)
                       VALUES($1,$2,$3,$4)
                       ON CONFLICT(country_code,item_code) DO UPDATE
                       SET quantity=inventory_items.quantity+EXCLUDED.quantity,updated_at=EXCLUDED.updated_at""",
                    (country_code,item["item_code"],q,now),
                )
                if item["item_code"] in BUILDING_OUTPUT:
                    for _ in range(int(q)):
                        await tx.execute(
                            """INSERT INTO country_buildings(country_code,building_code,level,built_at,active)
                               VALUES($1,$2,1,$3,1)""",
                            (country_code,item["item_code"],now),
                        )
            await tx.execute("DELETE FROM cart_items WHERE player_id=$1",(player_id,))
        return f"✅ خرید موفق\nمبلغ: {int(total):,}\nخزانه باقی‌مانده: {int(new_balance):,}"

    async def inventory_text(self,country_code):
        rows=await self.db.fetch(
            "SELECT item_code,quantity FROM inventory_items WHERE country_code=$1 AND quantity>0 ORDER BY item_code",
            (country_code,),
        )
        lines=["📦 انبار کشور",""]
        if not rows:
            lines.append("انبار خالی است.")
        for row in rows:
            item=self.items.get(row["item_code"],{"name_fa":row["item_code"]})
            lines.append(f"• {item['name_fa']}: {float(row['quantity']):,.0f}")
        return "\n".join(lines)

    async def produce_buildings(self,country_code=None):
        if country_code:
            buildings=await self.db.fetch("SELECT * FROM country_buildings WHERE active=1 AND country_code=$1",(country_code,))
        else:
            buildings=await self.db.fetch("SELECT * FROM country_buildings WHERE active=1")
        produced=0
        now=datetime.now(timezone.utc).isoformat()
        for building in buildings:
            output=BUILDING_OUTPUT.get(building["building_code"])
            if not output:
                continue
            item,base=output
            quantity=base*int(building.get("level") or 1)
            await self.db.execute(
                """INSERT INTO inventory_items(country_code,item_code,quantity,updated_at)
                   VALUES($1,$2,$3,$4)
                   ON CONFLICT(country_code,item_code) DO UPDATE
                   SET quantity=inventory_items.quantity+EXCLUDED.quantity,updated_at=EXCLUDED.updated_at""",
                (building["country_code"],item,quantity,now),
            )
            await self.db.execute("UPDATE country_buildings SET last_produced_at=$1 WHERE id=$2",(now,building["id"]))
            produced+=1
        return produced
