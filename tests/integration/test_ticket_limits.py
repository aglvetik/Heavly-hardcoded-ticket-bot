from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from bot.db.models import TicketModel, build_engine
from bot.discord_app.bootstrap import init_db
from bot.services.ticket_service import TicketService


@pytest.mark.asyncio
async def test_open_ticket_limit_blocks_after_three_open(db_url: str):
    engine, session_factory = build_engine(db_url)
    service = TicketService(SimpleNamespace(), session_factory)
    try:
        await init_db(engine)
        async with session_factory() as session:
            for index in range(3):
                session.add(
                    TicketModel(
                        guild_id="10",
                        number=5000 + index,
                        type="report",
                        creator_id="42",
                        channel_id=str(100 + index),
                        state="open",
                        created_at=datetime.utcnow(),
                    )
                )
            await session.commit()

        with pytest.raises(ValueError, match="У вас уже открыто максимальное количество тикетов."):
            await service._enforce_ticket_limits("10", "42")
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_total_ticket_limit_blocks_after_six_non_deleted(db_url: str):
    engine, session_factory = build_engine(db_url)
    service = TicketService(SimpleNamespace(), session_factory)
    try:
        await init_db(engine)
        async with session_factory() as session:
            for index in range(2):
                session.add(
                    TicketModel(
                        guild_id="10",
                        number=6000 + index,
                        type="report",
                        creator_id="42",
                        channel_id=str(200 + index),
                        state="open",
                        created_at=datetime.utcnow(),
                    )
                )
            for index in range(4):
                session.add(
                    TicketModel(
                        guild_id="10",
                        number=7000 + index,
                        type="question",
                        creator_id="42",
                        channel_id=str(300 + index),
                        state="closed",
                        created_at=datetime.utcnow(),
                    )
                )
            await session.commit()

        with pytest.raises(
            ValueError,
            match="Вы достигли общего лимита тикетов. Дождитесь, пока администрация удалит старые тикеты.",
        ):
            await service._enforce_ticket_limits("10", "42")
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_closed_tickets_do_not_count_toward_open_limit(db_url: str):
    engine, session_factory = build_engine(db_url)
    service = TicketService(SimpleNamespace(), session_factory)
    try:
        await init_db(engine)
        async with session_factory() as session:
            for index in range(2):
                session.add(
                    TicketModel(
                        guild_id="10",
                        number=8000 + index,
                        type="report",
                        creator_id="42",
                        channel_id=str(400 + index),
                        state="open",
                        created_at=datetime.utcnow(),
                    )
                )
            session.add(
                TicketModel(
                    guild_id="10",
                    number=9000,
                    type="question",
                    creator_id="42",
                    channel_id="999",
                    state="closed",
                    created_at=datetime.utcnow(),
                )
            )
            await session.commit()

        await service._enforce_ticket_limits("10", "42")
    finally:
        await engine.dispose()
