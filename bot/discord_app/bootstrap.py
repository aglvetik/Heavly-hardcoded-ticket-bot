"""Application entrypoint for the hardcoded RISE ticket bot."""

from __future__ import annotations

import asyncio
import logging
import os

from bot.core.rise_constants import (
    APPLICATION_ID_ENV_KEYS,
    COMMAND_SYNC_GUILD_ENV_KEY,
    DATABASE_URL_ENV_KEY,
    DEFAULT_DATABASE_URL,
    DISCORD_TOKEN_ENV_KEYS,
    LOG_LEVEL_ENV_KEY,
    MISSING_DISCORD_TOKEN_TEXT,
    SQLITE_SCHEMA_WARNING_TEXT,
)
from bot.db.models import Base, backup_and_recreate_sqlite, build_engine
from bot.discord_app.bot import RiseTicketBot


async def init_db(engine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def main() -> None:
    logging.basicConfig(level=os.getenv(LOG_LEVEL_ENV_KEY, "INFO"))
    logger = logging.getLogger("rise-ticket-bot")

    token = next((os.getenv(key) for key in DISCORD_TOKEN_ENV_KEYS if os.getenv(key)), None)
    if not token:
        raise RuntimeError(MISSING_DISCORD_TOKEN_TEXT)

    database_url = os.getenv(DATABASE_URL_ENV_KEY, DEFAULT_DATABASE_URL)
    application_id = next((os.getenv(key) for key in APPLICATION_ID_ENV_KEYS if os.getenv(key)), None)
    sync_guild_id = os.getenv(COMMAND_SYNC_GUILD_ENV_KEY)

    schema_result = backup_and_recreate_sqlite(database_url)
    if schema_result.backup_path is not None:
        logger.warning(
            SQLITE_SCHEMA_WARNING_TEXT,
            extra={
                "reason": schema_result.reason,
                "backup_path": str(schema_result.backup_path),
            },
        )

    engine, session_factory = build_engine(database_url)
    await init_db(engine)

    bot = RiseTicketBot(
        token=token,
        application_id=int(application_id) if application_id else None,
        engine=engine,
        session_factory=session_factory,
        command_sync_guild_id=int(sync_guild_id) if sync_guild_id else None,
    )
    async with bot:
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
