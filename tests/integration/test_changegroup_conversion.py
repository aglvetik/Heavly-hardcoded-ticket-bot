from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from bot.core.rise_constants import (
    ADMIN_ROLE_ID,
    APPEAL_ROLE_ID,
    APPEAL_TRANSCRIPT_CHANNEL_ID,
    EVENT_ROLE_ID,
    HR_TICKET_CATEGORY_ID,
    HR_ROLE_ID,
    MOD_ROLE_ID,
    REPORT_QUESTION_ACCESS_ROLE_ID_1,
    REPORT_QUESTION_ACCESS_ROLE_ID_2,
    REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID,
    TICKET_COUNTER_START,
    TICKET_CATEGORY_ID,
    TICKET_SPECS,
    VIP_TRANSCRIPT_CHANNEL_ID,
    VIP_ROLE_ID,
    get_all_effective_access_role_ids,
)
from bot.db.models import TicketModel, build_engine
from bot.discord_app.bootstrap import init_db
from bot.services import ticket_service as ticket_service_module
from bot.services.ticket_service import TicketService


@dataclass(frozen=True)
class FakePrincipal:
    id: int


@dataclass(frozen=True)
class FakeCategory:
    id: int
    name: str = "category"


class FakeMessage:
    def __init__(self, channel: "FakeChannel", message_id: int, *, view=None, embed=None, content: str = "") -> None:
        self.channel = channel
        self.id = message_id
        self.view = view
        self.content = content
        self.embeds = [embed] if embed is not None else []
        self.deleted = False

    async def edit(self, **kwargs):
        if "view" in kwargs:
            self.view = kwargs["view"]
        if "embed" in kwargs:
            embed = kwargs["embed"]
            self.embeds = [embed] if embed is not None else []
        return self

    async def delete(self) -> None:
        self.deleted = True


class FakeChannel:
    def __init__(
        self,
        channel_id: int,
        name: str,
        topic: str,
        overwrites: dict,
        *,
        category: FakeCategory | None = None,
    ) -> None:
        self.id = channel_id
        self.name = name
        self.topic = topic
        self.category = category
        self.overwrites = overwrites
        self._messages: dict[int, FakeMessage] = {}
        self._ordered_messages: list[FakeMessage] = []

    async def edit(self, **kwargs) -> None:
        if "name" in kwargs:
            self.name = kwargs["name"]
        if "topic" in kwargs:
            self.topic = kwargs["topic"]
        if "category" in kwargs:
            self.category = kwargs["category"]
        if "overwrites" in kwargs:
            self.overwrites = kwargs["overwrites"]

    async def set_permissions(self, target, *, overwrite=None) -> None:
        if overwrite is None:
            self.overwrites.pop(target, None)
        else:
            self.overwrites[target] = overwrite

    def seed_message(self, message: FakeMessage) -> FakeMessage:
        self._messages[message.id] = message
        self._ordered_messages.append(message)
        return message

    async def fetch_message(self, message_id: int) -> FakeMessage:
        return self._messages[message_id]

    async def history(self, *, limit=None, oldest_first=True):
        messages = [message for message in self._ordered_messages if not message.deleted]
        if not oldest_first:
            messages = list(reversed(messages))
        for message in messages[:limit] if limit is not None else messages:
            yield message

    @property
    def active_messages(self) -> list[FakeMessage]:
        return [message for message in self._ordered_messages if not message.deleted]


class FakeGuild:
    def __init__(self, channel: FakeChannel, creator: FakePrincipal) -> None:
        self.id = 10
        self.default_role = FakePrincipal(1)
        self.me = FakePrincipal(999)
        self._channels: dict[int, object] = {channel.id: channel}
        self._creator = creator
        self._roles = {
            int(ADMIN_ROLE_ID): FakePrincipal(int(ADMIN_ROLE_ID)),
            int(MOD_ROLE_ID): FakePrincipal(int(MOD_ROLE_ID)),
            int(REPORT_QUESTION_ACCESS_ROLE_ID_1): FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)),
            int(REPORT_QUESTION_ACCESS_ROLE_ID_2): FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)),
            int(HR_ROLE_ID): FakePrincipal(int(HR_ROLE_ID)),
            int(VIP_ROLE_ID): FakePrincipal(int(VIP_ROLE_ID)),
            int(APPEAL_ROLE_ID): FakePrincipal(int(APPEAL_ROLE_ID)),
            int(EVENT_ROLE_ID): FakePrincipal(int(EVENT_ROLE_ID)),
        }

    def add_channel(self, channel: object) -> None:
        self._channels[getattr(channel, "id")] = channel

    def get_channel(self, channel_id: int):
        return self._channels.get(channel_id)

    def get_role(self, role_id: int):
        return self._roles.get(role_id)

    def get_member(self, member_id: int):
        return self._creator if member_id == self._creator.id else None

    async def fetch_member(self, member_id: int):
        if member_id == self._creator.id:
            return self._creator
        raise AssertionError("unexpected fetch_member call")


@pytest.mark.asyncio
async def test_ticket_can_be_converted_multiple_times(db_url: str, monkeypatch: pytest.MonkeyPatch):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(ticket_service_module.discord, "CategoryChannel", FakeCategory)
    creator = FakePrincipal(42)
    main_category = FakeCategory(int(TICKET_CATEGORY_ID), "main")
    initial_overwrites = {
        FakePrincipal(1): SimpleNamespace(view_channel=False),
        creator: SimpleNamespace(view_channel=True),
        FakePrincipal(999): SimpleNamespace(view_channel=True),
        FakePrincipal(int(ADMIN_ROLE_ID)): SimpleNamespace(view_channel=True),
        FakePrincipal(int(MOD_ROLE_ID)): SimpleNamespace(view_channel=True),
        FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)): SimpleNamespace(view_channel=True),
        FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)): SimpleNamespace(view_channel=True),
    }
    channel = FakeChannel(
        555,
        f"report-тикет-{TICKET_COUNTER_START['report']}",
        f"rise-ticket:report:{TICKET_COUNTER_START['report']}",
        initial_overwrites,
    )
    guild = FakeGuild(channel, creator)
    channel.category = main_category
    guild.add_channel(main_category)
    bot = SimpleNamespace(get_guild=lambda guild_id: guild)
    service = TicketService(bot, session_factory)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        channel.seed_message(
            FakeMessage(
                channel,
                111,
                view=SimpleNamespace(children=[SimpleNamespace(custom_id="rise:close:ticket-1")]),
            )
        )
        async with session_factory() as session:
            session.add(
                TicketModel(
                    id="ticket-1",
                    guild_id="10",
                    number=TICKET_COUNTER_START["report"],
                    type="report",
                    creator_id="42",
                    channel_id="555",
                    state="open",
                    action_message_id="111",
                    created_at=datetime.utcnow(),
                )
            )
            await session.commit()
            row = (await session.execute(select(TicketModel))).scalar_one()
        updated = await service.change_ticket_group(row.id, "admin_complaint")

        assert updated.type == "admin_complaint"
        assert updated.number == TICKET_COUNTER_START["admin_complaint"]
        assert channel.name == f"админ-жалоба-{TICKET_COUNTER_START['admin_complaint']}"
        assert channel.topic == f"rise-ticket:admin_complaint:{TICKET_COUNTER_START['admin_complaint']}"
        assert guild.get_role(int(MOD_ROLE_ID)) not in channel.overwrites
        assert guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)) not in channel.overwrites
        assert guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)) not in channel.overwrites
        assert guild.get_role(int(APPEAL_ROLE_ID)) in channel.overwrites
        assert guild.get_role(int(ADMIN_ROLE_ID)) in channel.overwrites
        assert {str(role.id) for role in channel.overwrites} >= set(get_all_effective_access_role_ids("admin_complaint"))
        assert TICKET_SPECS[updated.type].transcript_channel_id == APPEAL_TRANSCRIPT_CHANNEL_ID

        updated = await service.change_ticket_group(updated.id, "vip")
        assert updated.type == "vip"
        assert updated.number == TICKET_COUNTER_START["vip"]
        assert channel.name == f"vip-ticket-{TICKET_COUNTER_START['vip']}"
        assert channel.topic == f"rise-ticket:vip:{TICKET_COUNTER_START['vip']}"
        assert guild.get_role(int(APPEAL_ROLE_ID)) not in channel.overwrites
        assert guild.get_role(int(ADMIN_ROLE_ID)) in channel.overwrites
        assert guild.get_role(int(VIP_ROLE_ID)) in channel.overwrites
        assert {str(role.id) for role in channel.overwrites} >= set(get_all_effective_access_role_ids("vip"))
        assert TICKET_SPECS[updated.type].transcript_channel_id == VIP_TRANSCRIPT_CHANNEL_ID

        updated = await service.change_ticket_group(updated.id, "question")
        assert updated.type == "question"
        assert updated.number == TICKET_COUNTER_START["question"]
        assert channel.name == f"тикет-{TICKET_COUNTER_START['question']}"
        assert channel.topic == f"rise-ticket:question:{TICKET_COUNTER_START['question']}"
        assert guild.get_role(int(VIP_ROLE_ID)) not in channel.overwrites
        assert guild.get_role(int(ADMIN_ROLE_ID)) in channel.overwrites
        assert guild.get_role(int(MOD_ROLE_ID)) in channel.overwrites
        assert guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)) in channel.overwrites
        assert guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)) in channel.overwrites
        assert {str(role.id) for role in channel.overwrites} >= set(get_all_effective_access_role_ids("question"))
        assert TICKET_SPECS[updated.type].transcript_channel_id == REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_changegroup_moves_hr_tickets_to_hr_category_and_back(db_url: str, monkeypatch: pytest.MonkeyPatch):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(ticket_service_module.discord, "CategoryChannel", FakeCategory)
    creator = FakePrincipal(42)
    main_category = FakeCategory(int(TICKET_CATEGORY_ID), "main")
    hr_category = FakeCategory(int(HR_TICKET_CATEGORY_ID), "hr")
    initial_overwrites = {
        FakePrincipal(1): SimpleNamespace(view_channel=False),
        creator: SimpleNamespace(view_channel=True),
        FakePrincipal(999): SimpleNamespace(view_channel=True),
        FakePrincipal(int(ADMIN_ROLE_ID)): SimpleNamespace(view_channel=True),
        FakePrincipal(int(MOD_ROLE_ID)): SimpleNamespace(view_channel=True),
        FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)): SimpleNamespace(view_channel=True),
        FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)): SimpleNamespace(view_channel=True),
    }
    channel = FakeChannel(
        555,
        f"report-ticket-{TICKET_COUNTER_START['report']}",
        f"rise-ticket:report:{TICKET_COUNTER_START['report']}",
        initial_overwrites,
        category=main_category,
    )
    guild = FakeGuild(channel, creator)
    guild.add_channel(main_category)
    guild.add_channel(hr_category)
    bot = SimpleNamespace(get_guild=lambda guild_id: guild)
    service = TicketService(bot, session_factory)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        channel.seed_message(
            FakeMessage(
                channel,
                111,
                view=SimpleNamespace(children=[SimpleNamespace(custom_id="rise:close:ticket-1")]),
            )
        )
        async with session_factory() as session:
            session.add(
                TicketModel(
                    id="ticket-1",
                    guild_id="10",
                    number=TICKET_COUNTER_START["report"],
                    type="report",
                    creator_id="42",
                    channel_id="555",
                    state="open",
                    action_message_id="111",
                    created_at=datetime.utcnow(),
                )
            )
            await session.commit()
            row = (await session.execute(select(TicketModel))).scalar_one()

        updated = await service.change_ticket_group(row.id, "hr")
        assert updated.type == "hr"
        assert channel.category == hr_category

        updated = await service.change_ticket_group(updated.id, "question")
        assert updated.type == "question"
        assert channel.category == main_category
    finally:
        await engine.dispose()
