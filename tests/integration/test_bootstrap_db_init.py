from __future__ import annotations

import sqlite3

import pytest
from sqlalchemy import inspect

from bot.db.models import backup_and_recreate_sqlite, build_engine, sqlite_database_path
from bot.discord_app.bootstrap import init_db


@pytest.mark.asyncio
async def test_init_db_creates_minimal_tables(db_url: str):
    engine, _ = build_engine(db_url)
    try:
        await init_db(engine)
        async with engine.begin() as conn:
            tables = await conn.run_sync(lambda sync_conn: set(inspect(sync_conn).get_table_names()))
        assert {"guilds", "counters", "tickets"}.issubset(tables)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_old_sqlite_schema_is_backed_up_and_recreated(db_url: str):
    db_path = sqlite_database_path(db_url)
    assert db_path is not None
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE guilds (id TEXT PRIMARY KEY, created_at TEXT)")
        conn.execute("CREATE TABLE tickets (id TEXT PRIMARY KEY, ticket_type_id TEXT)")
        conn.execute("CREATE TABLE counters (id TEXT PRIMARY KEY, current_value INTEGER)")
        conn.commit()

    result = backup_and_recreate_sqlite(db_url)
    assert result.backup_path is not None
    assert result.backup_path.exists()
    assert db_path.exists() is True

    engine, _ = build_engine(db_url)
    try:
        await init_db(engine)
        async with engine.begin() as conn:
            columns = await conn.run_sync(
                lambda sync_conn: [item["name"] for item in inspect(sync_conn).get_columns("tickets")]
            )
        assert columns == [
            "id",
            "guild_id",
            "number",
            "type",
            "creator_id",
            "channel_id",
            "state",
            "action_message_id",
            "close_confirm_message_id",
            "close_notice_message_id",
            "close_progress_message_id",
            "close_result_message_id",
            "closed_message_id",
            "transcript_channel_id",
            "transcript_message_id",
            "dm_channel_id",
            "dm_message_id",
            "created_at",
        ]
    finally:
        await engine.dispose()
