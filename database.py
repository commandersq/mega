from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    Boolean, DateTime, ForeignKey, Integer, String, Text,
    UniqueConstraint, func, select, update, delete, inspect,
)
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class BotRecord(Base):
    __tablename__ = "managed_bots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(64), index=True)
    bot_user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(128), default="")
    display_name: Mapped[str] = mapped_column(String(255), default="")
    platform: Mapped[str] = mapped_column(
        String(32), default="bale", server_default="bale", nullable=False
    )
    encrypted_token: Mapped[str] = mapped_column(Text)
    token_fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_admin_banned: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class BotUser(Base):
    __tablename__ = "bot_users"
    __table_args__ = (
        UniqueConstraint("bot_id", "user_id", name="uq_bot_user"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("managed_bots.id", ondelete="CASCADE"),
        index=True,
    )
    user_id: Mapped[str] = mapped_column(String(64))
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )
    message_count: Mapped[int] = mapped_column(Integer, default=0)


class BotAdmin(Base):
    __tablename__ = "bot_admins"
    __table_args__ = (UniqueConstraint("bot_id", "user_id", name="uq_bot_admin"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(ForeignKey("managed_bots.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(64))
    username: Mapped[str] = mapped_column(String(128), default="")
    level: Mapped[int] = mapped_column(Integer, default=3)


class BotBan(Base):
    __tablename__ = "bot_bans"
    __table_args__ = (UniqueConstraint("bot_id", "user_id", name="uq_bot_ban"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(ForeignKey("managed_bots.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class BotButton(Base):
    __tablename__ = "bot_buttons"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(ForeignKey("managed_bots.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(128))
    response: Mapped[str] = mapped_column(Text, default="")
    is_ticket: Mapped[bool] = mapped_column(Boolean, default=False)


class BotTicket(Base):
    __tablename__ = "bot_tickets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(ForeignKey("managed_bots.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(64))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class PlatformUser(Base):
    """People who have interacted with a Dkgap mother bot, grouped by messenger."""
    __tablename__ = "platform_users"
    __table_args__ = (UniqueConstraint("platform", "user_id", name="uq_platform_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    username: Mapped[str] = mapped_column(String(128), default="")
    first_name: Mapped[str] = mapped_column(String(255), default="")
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    message_count: Mapped[int] = mapped_column(Integer, default=0)


class BotWarning(Base):
    __tablename__ = "bot_warnings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(ForeignKey("managed_bots.id", ondelete="CASCADE"), index=True)
    warning_number: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Database:
    def __init__(self, url: str):
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

        if url.startswith("sqlite+aiosqlite:///"):
            path = url.replace("sqlite+aiosqlite:///", "", 1)
            if path and path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)

        self.engine = create_async_engine(url, pool_pre_ping=True)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @staticmethod
    def _migrate_schema(connection):
        """Apply additive migrations without dropping existing bot/user data."""
        inspector = inspect(connection)
        if "managed_bots" not in inspector.get_table_names():
            return
        columns = {column["name"] for column in inspector.get_columns("managed_bots")}
        if "platform" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE managed_bots "
                "ADD COLUMN platform VARCHAR(32) NOT NULL DEFAULT 'bale'"
            )
        if "is_admin_banned" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE managed_bots "
                "ADD COLUMN is_admin_banned BOOLEAN NOT NULL DEFAULT FALSE"
            )

    async def initialize(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(self._migrate_schema)

    async def close(self):
        await self.engine.dispose()

    async def list_bots(self, owner_id: str, platform: str | None = None):
        async with self.sessions() as session:
            query = select(BotRecord).where(BotRecord.owner_id == str(owner_id))
            if platform:
                query = query.where(BotRecord.platform == platform)
            rows = await session.scalars(query.order_by(BotRecord.id))
            return list(rows)

    async def list_all_bots(self, platform: str | None = None, offset=0, limit=8):
        async with self.sessions() as session:
            query = select(BotRecord)
            if platform:
                query = query.where(BotRecord.platform == str(platform))
            rows = await session.scalars(
                query.order_by(BotRecord.created_at.desc(), BotRecord.id.desc())
                .offset(max(0, int(offset))).limit(max(1, min(int(limit), 30)))
            )
            return list(rows)

    async def bot_counts(self, owner_id: str, platform: str):
        async with self.sessions() as session:
            total = await session.scalar(
                select(func.count()).select_from(BotRecord).where(
                    BotRecord.owner_id == str(owner_id),
                    BotRecord.platform == platform,
                )
            )
            active = await session.scalar(
                select(func.count()).select_from(BotRecord).where(
                    BotRecord.owner_id == str(owner_id),
                    BotRecord.platform == platform,
                    BotRecord.is_active.is_(True),
                )
            )
            return int(total or 0), int(active or 0)

    async def get_bot(self, bot_id: int):
        async with self.sessions() as session:
            return await session.get(BotRecord, bot_id)

    async def add_bot(
        self,
        owner_id,
        me,
        encrypted_token,
        fingerprint,
        limit=10,
        global_limit=100,
        platform="bale",
        active_limit=2,
    ):
        async with self.sessions() as session:
            async with session.begin():
                exists = await session.scalar(
                    select(BotRecord).where(
                        BotRecord.token_fingerprint == fingerprint
                    )
                )
                if exists:
                    return False, "این توکن قبلاً ثبت شده است.", None

                count = await session.scalar(
                    select(func.count())
                    .select_from(BotRecord)
                    .where(
                        BotRecord.owner_id == str(owner_id),
                        BotRecord.platform == platform,
                    )
                )
                if int(count or 0) >= limit:
                    return False, f"هر کاربر در این پلتفرم حداکثر {limit} ربات ثبت می‌کند.", None

                user_active_count = await session.scalar(
                    select(func.count())
                    .select_from(BotRecord)
                    .where(
                        BotRecord.owner_id == str(owner_id),
                        BotRecord.platform == platform,
                        BotRecord.is_active.is_(True),
                    )
                )
                can_activate = int(user_active_count or 0) < active_limit

                active_count = await session.scalar(
                    select(func.count())
                    .select_from(BotRecord)
                    .where(BotRecord.is_active.is_(True))
                )
                if int(active_count or 0) >= global_limit:
                    can_activate = False

                row = BotRecord(
                    owner_id=str(owner_id),
                    # Platform prefix prevents ID collisions between messengers.
                    bot_user_id=f"{platform}:{me.id}",
                    username=me.username or "",
                    display_name=me.first_name or "",
                    platform=platform,
                    encrypted_token=encrypted_token,
                    token_fingerprint=fingerprint,
                    is_active=can_activate,
                )
                session.add(row)
                await session.flush()
                if can_activate:
                    return True, "ربات ثبت و آماده اجرا شد.", row.id
                return True, (
                    f"ربات ثبت شد؛ چون سقف {active_limit} ربات فعال پر است، "
                    "فعلاً خاموش ذخیره شد. از فهرست ربات‌ها بعداً روشنش کن."
                ), row.id

    async def set_admin_banned(self, bot_id, banned=True):
        async with self.sessions() as session:
            row = await session.get(BotRecord, int(bot_id))
            if row is None:
                return None
            row.is_admin_banned = bool(banned)
            await session.commit()
            return row

    async def add_bot_warning(self, bot_id, reason):
        async with self.sessions() as session:
            async with session.begin():
                record = await session.get(BotRecord, int(bot_id))
                if record is None:
                    return None, 0, False
                count = await session.scalar(
                    select(func.count()).select_from(BotWarning).where(BotWarning.bot_id == int(bot_id))
                )
                if int(count or 0) >= 3:
                    return None, 3, True
                number = int(count or 0) + 1
                warning = BotWarning(
                    bot_id=int(bot_id), warning_number=number,
                    reason=str(reason).strip(),
                )
                session.add(warning)
                if number >= 3:
                    record.is_admin_banned = True
                await session.flush()
                return warning.id, number, number >= 3

    async def pending_bot_warnings(self, platform, limit=100):
        async with self.sessions() as session:
            rows = await session.execute(
                select(BotWarning, BotRecord)
                .join(BotRecord, BotRecord.id == BotWarning.bot_id)
                .where(BotRecord.platform == str(platform), BotWarning.delivered_at.is_(None))
                .order_by(BotWarning.id).limit(max(1, min(int(limit), 500)))
            )
            return list(rows)

    async def mark_bot_warning_delivered(self, warning_id):
        async with self.sessions() as session:
            row = await session.get(BotWarning, int(warning_id))
            if row is None or row.delivered_at is not None:
                return False
            row.delivered_at = datetime.now(timezone.utc)
            await session.commit()
            return True

    async def bot_warning_count(self, bot_id):
        async with self.sessions() as session:
            count = await session.scalar(
                select(func.count()).select_from(BotWarning).where(BotWarning.bot_id == int(bot_id))
            )
            return int(count or 0)

    async def list_bot_warnings(self, bot_id):
        async with self.sessions() as session:
            rows = await session.scalars(
                select(BotWarning).where(BotWarning.bot_id == int(bot_id)).order_by(BotWarning.id)
            )
            return list(rows)

    async def set_active(self, bot_id, owner_id, active):
        async with self.sessions() as session:
            result = await session.execute(
                update(BotRecord)
                .where(
                    BotRecord.id == bot_id,
                    BotRecord.owner_id == str(owner_id),
                )
                .values(is_active=active)
            )
            await session.commit()
            return bool(result.rowcount)

    async def delete_bot(self, bot_id, owner_id):
        async with self.sessions() as session:
            await session.execute(
                delete(BotUser).where(BotUser.bot_id == bot_id)
            )
            result = await session.execute(
                delete(BotRecord).where(
                    BotRecord.id == bot_id,
                    BotRecord.owner_id == str(owner_id),
                )
            )
            await session.commit()
            return bool(result.rowcount)

    async def record_message(self, bot_id, user_id):
        now = datetime.now(timezone.utc)
        async with self.sessions() as session:
            async with session.begin():
                row = await session.scalar(
                    select(BotUser).where(
                        BotUser.bot_id == bot_id,
                        BotUser.user_id == str(user_id),
                    )
                )
                if row is None:
                    session.add(
                        BotUser(
                            bot_id=bot_id,
                            user_id=str(user_id),
                            first_seen=now,
                            last_seen=now,
                            message_count=1,
                        )
                    )
                else:
                    row.last_seen = now
                    row.message_count += 1

    async def get_stats(self, bot_id):
        today = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        async with self.sessions() as session:
            total = await session.scalar(
                select(func.count())
                .select_from(BotUser)
                .where(BotUser.bot_id == bot_id)
            )
            messages = await session.scalar(
                select(func.coalesce(func.sum(BotUser.message_count), 0))
                .where(BotUser.bot_id == bot_id)
            )
            new = await session.scalar(
                select(func.count())
                .select_from(BotUser)
                .where(
                    BotUser.bot_id == bot_id,
                    BotUser.first_seen >= today,
                )
            )
            active = await session.scalar(
                select(func.count())
                .select_from(BotUser)
                .where(
                    BotUser.bot_id == bot_id,
                    BotUser.last_seen >= today,
                )
            )
            return {
                "users": int(total or 0),
                "messages": int(messages or 0),
                "today_new": int(new or 0),
                "active_today": int(active or 0),
            }


    async def add_admin(self, bot_id, user_id, level=3, username=""):
        async with self.sessions() as session:
            row = await session.scalar(select(BotAdmin).where(BotAdmin.bot_id == bot_id, BotAdmin.user_id == str(user_id)))
            if row:
                row.level = int(level)
                row.username = username or row.username
            else:
                session.add(BotAdmin(bot_id=bot_id, user_id=str(user_id), level=int(level), username=username or ""))
            await session.commit()
            return True

    async def list_admins(self, bot_id):
        async with self.sessions() as session:
            rows = await session.scalars(select(BotAdmin).where(BotAdmin.bot_id == bot_id).order_by(BotAdmin.level))
            return list(rows)

    async def get_admin(self, bot_id, user_id):
        async with self.sessions() as session:
            return await session.scalar(select(BotAdmin).where(BotAdmin.bot_id == bot_id, BotAdmin.user_id == str(user_id)))

    async def remove_admin(self, bot_id, user_id):
        async with self.sessions() as session:
            result = await session.execute(delete(BotAdmin).where(BotAdmin.bot_id == bot_id, BotAdmin.user_id == str(user_id)))
            await session.commit()
            return bool(result.rowcount)

    async def set_banned(self, bot_id, user_id, banned=True):
        async with self.sessions() as session:
            if banned:
                exists = await session.scalar(select(BotBan).where(BotBan.bot_id == bot_id, BotBan.user_id == str(user_id)))
                if not exists:
                    session.add(BotBan(bot_id=bot_id, user_id=str(user_id)))
            else:
                await session.execute(delete(BotBan).where(BotBan.bot_id == bot_id, BotBan.user_id == str(user_id)))
            await session.commit()
            return True

    async def is_banned(self, bot_id, user_id):
        async with self.sessions() as session:
            return bool(await session.scalar(select(BotBan.id).where(BotBan.bot_id == bot_id, BotBan.user_id == str(user_id))))

    async def list_users(self, bot_id, offset=0, limit=10):
        async with self.sessions() as session:
            rows = await session.scalars(select(BotUser).where(BotUser.bot_id == bot_id).order_by(BotUser.last_seen.desc()).offset(offset).limit(limit))
            return list(rows)

    async def find_users(self, bot_id, query, limit=20):
        async with self.sessions() as session:
            rows = await session.scalars(select(BotUser).where(BotUser.bot_id == bot_id, BotUser.user_id.contains(str(query))).limit(limit))
            return list(rows)

    async def save_button(self, bot_id, label, response="", is_ticket=False):
        async with self.sessions() as session:
            if is_ticket:
                await session.execute(update(BotButton).where(BotButton.bot_id == bot_id).values(is_ticket=False))
            row = BotButton(bot_id=bot_id, label=label, response=response, is_ticket=is_ticket)
            session.add(row)
            await session.commit()
            return row.id

    async def list_buttons(self, bot_id):
        async with self.sessions() as session:
            rows = await session.scalars(select(BotButton).where(BotButton.bot_id == bot_id).order_by(BotButton.id))
            return list(rows)

    async def get_button(self, bot_id, label):
        async with self.sessions() as session:
            return await session.scalar(select(BotButton).where(BotButton.bot_id == bot_id, BotButton.label == label))

    async def add_ticket(self, bot_id, user_id, content):
        async with self.sessions() as session:
            row = BotTicket(bot_id=bot_id, user_id=str(user_id), content=content)
            session.add(row)
            await session.commit()
            return row.id

    async def user_ids(self, bot_id):
        async with self.sessions() as session:
            rows = await session.scalars(
                select(BotUser.user_id).where(BotUser.bot_id == bot_id)
            )
            return list(rows)

    async def record_platform_user(self, platform, user_id, username="", first_name=""):
        now = datetime.now(timezone.utc)
        async with self.sessions() as session:
            async with session.begin():
                row = await session.scalar(select(PlatformUser).where(
                    PlatformUser.platform == str(platform),
                    PlatformUser.user_id == str(user_id),
                ))
                if row is None:
                    row = PlatformUser(
                        platform=str(platform), user_id=str(user_id),
                        username=str(username or ""), first_name=str(first_name or ""),
                        first_seen=now, last_seen=now, message_count=1,
                    )
                    session.add(row)
                else:
                    row.last_seen = now
                    row.message_count += 1
                    if username:
                        row.username = str(username)
                    if first_name:
                        row.first_name = str(first_name)
                return bool(row.is_banned)

    async def platform_user_counts(self):
        async with self.sessions() as session:
            rows = await session.execute(
                select(PlatformUser.platform, func.count(PlatformUser.id))
                .group_by(PlatformUser.platform)
            )
            return {str(platform): int(count or 0) for platform, count in rows}

    async def list_platform_users(self, platform=None, offset=0, limit=10):
        async with self.sessions() as session:
            query = select(PlatformUser)
            if platform:
                query = query.where(PlatformUser.platform == str(platform))
            rows = await session.scalars(
                query.order_by(PlatformUser.last_seen.desc(), PlatformUser.id.desc())
                .offset(max(0, int(offset))).limit(max(1, min(int(limit), 50)))
            )
            return list(rows)

    async def get_platform_user(self, platform, user_id):
        async with self.sessions() as session:
            return await session.scalar(select(PlatformUser).where(
                PlatformUser.platform == str(platform),
                PlatformUser.user_id == str(user_id),
            ))

    async def is_platform_user_banned(self, platform, user_id):
        async with self.sessions() as session:
            row = await session.scalar(select(PlatformUser.is_banned).where(
                PlatformUser.platform == str(platform),
                PlatformUser.user_id == str(user_id),
            ))
            return bool(row)

    async def set_platform_user_banned(self, platform, user_id, banned=True):
        async with self.sessions() as session:
            row = await session.scalar(select(PlatformUser).where(
                PlatformUser.platform == str(platform),
                PlatformUser.user_id == str(user_id),
            ))
            if row is None:
                return False
            row.is_banned = bool(banned)
            await session.commit()
            return True

    async def platform_user_ids(self, platform):
        async with self.sessions() as session:
            rows = await session.scalars(select(PlatformUser.user_id).where(
                PlatformUser.platform == str(platform),
                PlatformUser.is_banned.is_(False),
            ))
            return list(rows)

