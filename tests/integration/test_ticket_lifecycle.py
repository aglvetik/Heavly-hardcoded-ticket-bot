from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from types import SimpleNamespace

import discord
import pytest
from sqlalchemy import select

from bot.core.rise_constants import (
    ADMIN_ROLE_ID,
    APPEAL_ROLE_ID,
    APPEAL_TRANSCRIPT_CHANNEL_ID,
    CLOSED_STATE_BLOCK_TEXT,
    CLOSE_CONFIRM_OPEN_FAILED_TEXT,
    EVENT_ROLE_ID,
    EVENT_TRANSCRIPT_CHANNEL_ID,
    HR_ROLE_ID,
    HR_TRANSCRIPT_CHANNEL_ID,
    MOD_ROLE_ID,
    REPORT_QUESTION_ACCESS_ROLE_ID_1,
    REPORT_QUESTION_ACCESS_ROLE_ID_2,
    REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID,
    TRANSCRIPT_STATUS_SAVING,
    TRANSCRIPT_STATUS_UPDATED,
    VIP_ROLE_ID,
    VIP_TRANSCRIPT_CHANNEL_ID,
)
from bot.db.models import TicketModel, build_engine
from bot.discord_app.bootstrap import init_db
from bot.discord_app.bot import RiseTicketBot
from bot.discord_app.views.ticket_actions import CloseConfirmView, ClosedTicketView, OpenTicketView
from bot.services import ticket_service as ticket_service_module
from bot.services import transcript_service as transcript_service_module
from bot.services.ticket_service import TicketRecord, TicketService
from bot.services.transcript_service import TranscriptService


class FakePrincipal:
    def __init__(self, principal_id: int, name: str = "user") -> None:
        self.id = principal_id
        self._name = name
        self.display_avatar = SimpleNamespace(url=f"https://example.com/{principal_id}.png")
        self.guild_permissions = SimpleNamespace(manage_guild=True)

    @property
    def mention(self) -> str:
        return f"<@{self.id}>"

    def __str__(self) -> str:
        return self._name


def _components_from_view(view) -> list[SimpleNamespace]:
    if view is None:
        return []
    children = [
        SimpleNamespace(custom_id=getattr(child, "custom_id", None))
        for child in getattr(view, "children", [])
    ]
    return [SimpleNamespace(children=children)] if children else []


class FakeMessage:
    def __init__(
        self,
        channel,
        message_id: int,
        *,
        author,
        content: str | None = None,
        embed=None,
        view=None,
        attachments: list | None = None,
    ) -> None:
        self.channel = channel
        self.id = message_id
        self.author = author
        self.content = content or ""
        self.embeds = [embed] if embed is not None else []
        self.view = view
        self.components = _components_from_view(view)
        self.attachments = attachments or []
        self.created_at = datetime.now(timezone.utc)
        self.deleted = False

    async def delete(self) -> None:
        self.deleted = True

    async def edit(self, **kwargs):
        if "content" in kwargs:
            self.content = kwargs["content"] or ""
        if "embed" in kwargs:
            embed = kwargs["embed"]
            self.embeds = [embed] if embed is not None else []
        if "embeds" in kwargs:
            self.embeds = list(kwargs["embeds"])
        if "attachments" in kwargs:
            self.attachments = list(kwargs["attachments"])
        if "view" in kwargs:
            self.view = kwargs["view"]
            self.components = _components_from_view(kwargs["view"])
        return self


class FakeChannel:
    def __init__(self, channel_id: int, name: str, *, topic: str = "", bot_author=None) -> None:
        self.id = channel_id
        self.name = name
        self.topic = topic
        self.category = SimpleNamespace(name="RISE")
        self.overwrites = {}
        self.edit_calls: list[dict] = []
        self._messages: dict[int, FakeMessage] = {}
        self._ordered_messages: list[FakeMessage] = []
        self._next_message_id = 1000
        self.bot_author = bot_author or FakePrincipal(999, "Ticket Tool#6207")
        self.deleted = False

    def seed_message(self, message: FakeMessage) -> FakeMessage:
        self._messages[message.id] = message
        self._ordered_messages.append(message)
        self._next_message_id = max(self._next_message_id, message.id + 1)
        return message

    async def send(self, content=None, *, embed=None, view=None, file=None):
        message = FakeMessage(
            self,
            self._next_message_id,
            author=self.bot_author,
            content=content,
            embed=embed,
            view=view,
            attachments=[file] if file is not None else [],
        )
        self._next_message_id += 1
        self.seed_message(message)
        return message

    async def edit(self, **kwargs) -> None:
        self.edit_calls.append(dict(kwargs))
        if "name" in kwargs:
            self.name = kwargs["name"]
        if "topic" in kwargs:
            self.topic = kwargs["topic"]
        if "overwrites" in kwargs:
            self.overwrites = kwargs["overwrites"]

    async def set_permissions(self, target, *, overwrite=None) -> None:
        if overwrite is None:
            self.overwrites.pop(target, None)
        else:
            self.overwrites[target] = overwrite

    async def fetch_message(self, message_id: int) -> FakeMessage:
        return self._messages[message_id]

    async def delete(self, *, reason: str | None = None) -> None:
        self.deleted = True

    async def history(self, *, limit=None, oldest_first=True):
        messages = [message for message in self._ordered_messages if not message.deleted]
        if not oldest_first:
            messages = list(reversed(messages))
        for message in messages[:limit] if limit is not None else messages:
            yield message

    @property
    def active_messages(self) -> list[FakeMessage]:
        return [message for message in self._ordered_messages if not message.deleted]


class FakeChannelWithoutMessageView(FakeChannel):
    async def send(self, content=None, *, embed=None, view=None, file=None):
        message = await super().send(content=content, embed=embed, view=view, file=file)
        if view is not None and hasattr(message, "view"):
            delattr(message, "view")
        return message


class FakeGuild:
    def __init__(self, ticket_channel: FakeChannel, creator: FakePrincipal, bot_member: FakePrincipal) -> None:
        self.id = 10
        self.default_role = FakePrincipal(1, "@everyone")
        self.me = bot_member
        self._creator = creator
        self._channels: dict[int, object] = {ticket_channel.id: ticket_channel}
        self._roles = {
            int(ADMIN_ROLE_ID): FakePrincipal(int(ADMIN_ROLE_ID), "Admin"),
            int(MOD_ROLE_ID): FakePrincipal(int(MOD_ROLE_ID), "Mod"),
            int(REPORT_QUESTION_ACCESS_ROLE_ID_1): FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_1), "ReportExtra1"),
            int(REPORT_QUESTION_ACCESS_ROLE_ID_2): FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_2), "ReportExtra2"),
            int(HR_ROLE_ID): FakePrincipal(int(HR_ROLE_ID), "HR"),
            int(VIP_ROLE_ID): FakePrincipal(int(VIP_ROLE_ID), "VIP"),
            int(APPEAL_ROLE_ID): FakePrincipal(int(APPEAL_ROLE_ID), "Appeal"),
            int(EVENT_ROLE_ID): FakePrincipal(int(EVENT_ROLE_ID), "Event"),
        }

    def add_channel(self, channel: FakeChannel) -> None:
        self._channels[channel.id] = channel

    def get_channel(self, channel_id: int):
        return self._channels.get(channel_id)

    def get_role(self, role_id: int):
        return self._roles.get(role_id)

    def get_member(self, member_id: int):
        if member_id == self._creator.id:
            return self._creator
        if member_id == self.me.id:
            return self.me
        return None

    async def fetch_member(self, member_id: int):
        member = self.get_member(member_id)
        if member is None:
            raise AssertionError("unexpected fetch_member call")
        return member


class FakeBot:
    def __init__(self, guild: FakeGuild, creator: FakePrincipal, bot_member: FakePrincipal, dm_channel: FakeChannel) -> None:
        self._guild = guild
        self._creator = creator
        self._bot_member = bot_member
        self.view_calls: list[tuple[str, int | None]] = []
        self.views_by_message_id: dict[int | None, object] = {}
        self._dm_user = SimpleNamespace(
            id=creator.id,
            display_avatar=creator.display_avatar,
            dm_channel=dm_channel,
            create_dm=self._create_dm,
        )
        self.guilds = [guild]

    async def _create_dm(self):
        return self._dm_user.dm_channel

    def get_guild(self, guild_id: int):
        return self._guild if guild_id == self._guild.id else None

    def get_user(self, user_id: int):
        if user_id == self._creator.id:
            return self._dm_user
        if user_id == self._bot_member.id:
            return self._bot_member
        return None

    async def fetch_user(self, user_id: int):
        user = self.get_user(user_id)
        if user is None:
            raise AssertionError("unexpected fetch_user call")
        return user

    def add_view(self, view, message_id=None):
        self.view_calls.append((type(view).__name__, message_id))
        self.views_by_message_id[message_id] = view


def _make_ticket_row(**overrides) -> TicketModel:
    base = dict(
        id="ticket-1",
        guild_id="10",
        number=5000,
        type="report",
        creator_id="42",
        channel_id="555",
        state="open",
        action_message_id="111",
        created_at=datetime.utcnow(),
    )
    base.update(overrides)
    return TicketModel(**base)


async def _load_ticket(session_factory, ticket_id: str = "ticket-1") -> TicketModel:
    async with session_factory() as session:
        return (await session.execute(select(TicketModel).where(TicketModel.id == ticket_id))).scalar_one()


def _active_status_messages(channel: FakeChannel) -> list[FakeMessage]:
    results: list[FakeMessage] = []
    for message in channel.active_messages:
        if not message.embeds:
            continue
        description = message.embeds[0].description or ""
        if (
            description.startswith("Тикет закрыт ")
            or description == "Transcript saving"
            or description.startswith("Transcript sent to ")
            or description == "Транскрипт обновлён."
        ):
            results.append(message)
    return results


def _open_control_messages(channel: FakeChannel) -> list[FakeMessage]:
    return [message for message in channel.active_messages if isinstance(message.view, OpenTicketView)]


def _closed_control_messages(channel: FakeChannel) -> list[FakeMessage]:
    return [message for message in channel.active_messages if isinstance(message.view, ClosedTicketView)]


def _closed_notice_messages(channel: FakeChannel) -> list[FakeMessage]:
    results: list[FakeMessage] = []
    for message in channel.active_messages:
        if not message.embeds:
            continue
        description = message.embeds[0].description or ""
        if CLOSED_STATE_BLOCK_TEXT in description:
            results.append(message)
    return results


def _status_count(channel: FakeChannel, text: str) -> int:
    return sum(1 for message in _active_status_messages(channel) if (message.embeds[0].description or "") == text)


class _FakeInteractionResponse:
    def __init__(self, interaction) -> None:
        self._interaction = interaction
        self._done = False

    def is_done(self) -> bool:
        return self._done

    async def defer(self, *, ephemeral: bool = False) -> None:
        self._done = True

    async def send_message(self, *args, **kwargs) -> None:
        self._done = True
        self._interaction.sent_payloads.append((args, kwargs))


class _FakeInteractionFollowup:
    def __init__(self, interaction) -> None:
        self._interaction = interaction

    async def send(self, *args, **kwargs) -> None:
        self._interaction.sent_payloads.append((args, kwargs))
        return None


class _FakeInteraction:
    def __init__(self, *, user, message=None) -> None:
        self.user = user
        self.message = message
        self.sent_payloads: list[tuple[tuple, dict]] = []
        self.response = _FakeInteractionResponse(self)
        self.followup = _FakeInteractionFollowup(self)


class _FailingCloseConfirmationService:
    async def show_close_confirmation(self, ticket_id: str) -> None:
        raise AttributeError("'Message' object has no attribute 'view'")


@pytest.mark.asyncio
async def test_close_reopen_close_again_updates_transcript_and_closed_state(db_url: str, monkeypatch: pytest.MonkeyPatch):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(transcript_service_module.discord, "TextChannel", FakeChannel)

    creator = FakePrincipal(42, "impresent#0")
    bot_member = FakePrincipal(999, "Ticket Tool#6207")
    ticket_channel = FakeChannel(555, "report-тикет-5000", topic="rise-ticket:report:5000", bot_author=bot_member)
    transcript_channel = FakeChannel(int(REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID), "transcripts-report", bot_author=bot_member)
    dm_channel = FakeChannel(7777, "dm-42", bot_author=bot_member)
    action_message = ticket_channel.seed_message(
        FakeMessage(ticket_channel, 111, author=bot_member, embed=None, view=OpenTicketView("ticket-1", SimpleNamespace()))
    )
    ticket_channel.seed_message(
        FakeMessage(ticket_channel, 112, author=creator, content="Первое сообщение игрока")
    )

    guild = FakeGuild(ticket_channel, creator, bot_member)
    guild.add_channel(transcript_channel)
    bot = FakeBot(guild, creator, bot_member, dm_channel)
    service = TicketService(bot, session_factory)
    bot.ticket_service = service
    bot.transcript_service = TranscriptService(bot)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        async with session_factory() as session:
            session.add(_make_ticket_row())
            await session.commit()

        await service.close_ticket("ticket-1", creator)
        first_closed = await _load_ticket(session_factory)
        first_closed_message_id = first_closed.closed_message_id
        first_transcript_message_id = first_closed.transcript_message_id

        assert first_closed.state == "closed"
        assert first_closed.closed_message_id is not None
        assert first_closed.transcript_channel_id == REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID
        assert first_closed.transcript_message_id is not None
        assert service._ticket_view_messages[("ticket-1", "closed")] == first_closed.closed_message_id
        assert action_message.view is None
        assert len([m for m in ticket_channel.active_messages if isinstance(m.view, ClosedTicketView)]) == 1
        assert len(transcript_channel.active_messages) == 1
        assert len(dm_channel.active_messages) == 1
        assert ticket_channel.name == "закрытый-5000"
        assert ticket_channel.overwrites[creator].view_channel is False

        with pytest.raises(ValueError, match="Тикет уже закрыт."):
            await service.close_ticket("ticket-1", creator)
        assert len(transcript_channel.active_messages) == 1
        assert len([m for m in ticket_channel.active_messages if isinstance(m.view, ClosedTicketView)]) == 1

        await service.reopen_ticket("ticket-1")
        reopened = await _load_ticket(session_factory)
        assert reopened.state == "open"
        assert reopened.closed_message_id is None
        assert service._ticket_view_messages[("ticket-1", "open")] == reopened.action_message_id
        assert ("ticket-1", "closed") not in service._ticket_view_messages
        assert ticket_channel.name == "report-тикет-5000"
        assert action_message.view is not None
        assert isinstance(action_message.view, OpenTicketView)
        old_closed_message = ticket_channel._messages[int(first_closed_message_id)]
        assert old_closed_message.deleted is True
        assert ticket_channel.overwrites[creator].view_channel is True
        assert _active_status_messages(ticket_channel) == []

        await service.close_ticket("ticket-1", creator)
        second_closed = await _load_ticket(session_factory)
        assert second_closed.state == "closed"
        assert second_closed.closed_message_id != first_closed_message_id
        assert second_closed.transcript_message_id == first_transcript_message_id
        assert service._ticket_view_messages[("ticket-1", "closed")] == second_closed.closed_message_id
        assert len(transcript_channel.active_messages) == 1
        assert len(dm_channel.active_messages) == 1
        assert action_message.view is None
        active_closed_messages = [m for m in ticket_channel.active_messages if isinstance(m.view, ClosedTicketView)]
        assert len(active_closed_messages) == 1
        assert ticket_channel.name == "закрытый-5000"
        assert ticket_channel.overwrites[creator].view_channel is False

        await service.reopen_ticket("ticket-1")
        reopened_again = await _load_ticket(session_factory)
        assert reopened_again.state == "open"
        assert reopened_again.closed_message_id is None
        assert service._ticket_view_messages[("ticket-1", "open")] == reopened_again.action_message_id
        assert isinstance(action_message.view, OpenTicketView)
        assert _active_status_messages(ticket_channel) == []

        await service.close_ticket("ticket-1", creator)
        third_closed = await _load_ticket(session_factory)
        assert third_closed.state == "closed"
        assert service._ticket_view_messages[("ticket-1", "closed")] == third_closed.closed_message_id
        assert len(transcript_channel.active_messages) == 1
        assert len(dm_channel.active_messages) == 1
        assert len([m for m in ticket_channel.active_messages if isinstance(m.view, ClosedTicketView)]) == 1
        assert bot.view_calls == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_repeated_reopen_close_cycles_keep_single_open_and_closed_ui(
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(transcript_service_module.discord, "TextChannel", FakeChannel)

    creator = FakePrincipal(42, "impresent#0")
    bot_member = FakePrincipal(999, "Ticket Tool#6207")
    ticket_channel = FakeChannel(555, "report-Ñ‚Ð¸ÐºÐµÑ‚-5000", topic="rise-ticket:report:5000", bot_author=bot_member)
    transcript_channel = FakeChannel(int(REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID), "transcripts-report", bot_author=bot_member)
    dm_channel = FakeChannel(7777, "dm-42", bot_author=bot_member)
    ticket_channel.seed_message(
        FakeMessage(ticket_channel, 111, author=bot_member, embed=None, view=OpenTicketView("ticket-1", SimpleNamespace()))
    )
    ticket_channel.seed_message(FakeMessage(ticket_channel, 112, author=creator, content="cycle test"))

    guild = FakeGuild(ticket_channel, creator, bot_member)
    guild.add_channel(transcript_channel)
    bot = FakeBot(guild, creator, bot_member, dm_channel)
    service = TicketService(bot, session_factory)
    bot.ticket_service = service
    bot.transcript_service = TranscriptService(bot)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        async with session_factory() as session:
            session.add(_make_ticket_row())
            await session.commit()

        for cycle in range(4):
            await service.close_ticket("ticket-1", creator)
            closed_row = await _load_ticket(session_factory)
            assert ticket_channel.name == "закрытый-5000"
            assert service._ticket_view_messages[("ticket-1", "closed")] == closed_row.closed_message_id
            assert _open_control_messages(ticket_channel) == []
            assert len(_closed_control_messages(ticket_channel)) == 1
            assert len(_closed_notice_messages(ticket_channel)) == 1
            active_statuses = _active_status_messages(ticket_channel)
            descriptions = [(message.embeds[0].description or "") for message in active_statuses]
            assert len(active_statuses) == 2
            assert TRANSCRIPT_STATUS_SAVING not in descriptions
            if cycle == 0:
                assert f"Transcript sent to <@{creator.id}>" in descriptions
            else:
                assert TRANSCRIPT_STATUS_UPDATED in descriptions
            assert len(transcript_channel.active_messages) == 1
            assert len(dm_channel.active_messages) == 1

            if cycle == 3:
                break

            await service.reopen_ticket("ticket-1")
            reopened_row = await _load_ticket(session_factory)
            assert ticket_channel.name == "report-тикет-5000"
            assert service._ticket_view_messages[("ticket-1", "open")] == reopened_row.action_message_id
            assert len(_open_control_messages(ticket_channel)) == 1
            assert _active_status_messages(ticket_channel) == []
            assert _closed_notice_messages(ticket_channel) == []
            assert _closed_control_messages(ticket_channel) == []
            assert bot.view_calls == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_edit_channel_name_if_needed_skips_noop_patch() -> None:
    service = TicketService(SimpleNamespace(), None)
    channel = FakeChannel(555, "report-тикет-5000")

    changed = await service._edit_channel_name_if_needed(channel, "report-тикет-5000", reason="noop")

    assert changed is False
    assert channel.edit_calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("conversion_path", "expected_channel_name", "expected_transcript_channel"),
    [
        (["admin_complaint"], "закрытый-700", APPEAL_TRANSCRIPT_CHANNEL_ID),
        (["admin_complaint", "vip"], "закрытый-1250", VIP_TRANSCRIPT_CHANNEL_ID),
    ],
)
async def test_converted_ticket_still_finishes_in_closed_state(
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
    conversion_path: list[str],
    expected_channel_name: str,
    expected_transcript_channel: str,
):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(transcript_service_module.discord, "TextChannel", FakeChannel)

    creator = FakePrincipal(42, "impresent#0")
    bot_member = FakePrincipal(999, "Ticket Tool#6207")
    ticket_channel = FakeChannel(555, "report-тикет-5000", topic="rise-ticket:report:5000", bot_author=bot_member)
    ticket_channel.seed_message(
        FakeMessage(ticket_channel, 111, author=bot_member, embed=None, view=OpenTicketView("ticket-1", SimpleNamespace()))
    )
    ticket_channel.seed_message(FakeMessage(ticket_channel, 112, author=creator, content="Сообщение игрока"))

    guild = FakeGuild(ticket_channel, creator, bot_member)
    guild.add_channel(FakeChannel(int(REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID), "report-dst", bot_author=bot_member))
    guild.add_channel(FakeChannel(int(VIP_TRANSCRIPT_CHANNEL_ID), "vip-dst", bot_author=bot_member))
    guild.add_channel(FakeChannel(int(APPEAL_TRANSCRIPT_CHANNEL_ID), "appeal-dst", bot_author=bot_member))
    guild.add_channel(FakeChannel(int(HR_TRANSCRIPT_CHANNEL_ID), "hr-dst", bot_author=bot_member))
    guild.add_channel(FakeChannel(int(EVENT_TRANSCRIPT_CHANNEL_ID), "event-dst", bot_author=bot_member))
    dm_channel = FakeChannel(8888, "dm-42", bot_author=bot_member)
    bot = FakeBot(guild, creator, bot_member, dm_channel)
    service = TicketService(bot, session_factory)
    bot.ticket_service = service
    bot.transcript_service = TranscriptService(bot)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        async with session_factory() as session:
            session.add(_make_ticket_row())
            await session.commit()

        current_ticket_id = "ticket-1"
        for target_type in conversion_path:
            updated = await service.change_ticket_group(current_ticket_id, target_type)
            current_ticket_id = updated.id

        await service.close_ticket(current_ticket_id, creator)
        closed = await _load_ticket(session_factory, current_ticket_id)

        assert closed.state == "closed"
        assert closed.closed_message_id is not None
        assert closed.transcript_channel_id == expected_transcript_channel
        assert ticket_channel.name == expected_channel_name
        active_closed_messages = [m for m in ticket_channel.active_messages if isinstance(m.view, ClosedTicketView)]
        assert len(active_closed_messages) == 1

        await service.reopen_ticket(current_ticket_id)
        reopened = await _load_ticket(session_factory, current_ticket_id)
        assert reopened.state == "open"
        assert reopened.closed_message_id is None
        assert _active_status_messages(ticket_channel) == []

        await service.close_ticket(current_ticket_id, creator)
        reclosed = await _load_ticket(session_factory, current_ticket_id)
        assert reclosed.state == "closed"
        assert reclosed.transcript_channel_id == expected_transcript_channel
        assert len([m for m in ticket_channel.active_messages if isinstance(m.view, ClosedTicketView)]) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_restore_views_uses_tracked_ticket_message_ids():
    open_ticket = TicketRecord(
        id="open-1",
        guild_id="10",
        number=5000,
        type="report",
        creator_id="42",
        channel_id="555",
        state="open",
        created_at=datetime.utcnow(),
        action_message_id="111",
        close_confirm_message_id="333",
    )
    closed_ticket = TicketRecord(
        id="closed-1",
        guild_id="10",
        number=700,
        type="admin_complaint",
        creator_id="42",
        channel_id="556",
        state="closed",
        created_at=datetime.utcnow(),
        closed_message_id="222",
    )

    calls: list[tuple[str, int | None]] = []
    remembered: list[tuple[str, str, str, str]] = []

    async def restore_runtime_tickets():
        return [open_ticket, closed_ticket]

    fake_bot = SimpleNamespace(
        ticket_service=SimpleNamespace(
            restore_runtime_tickets=restore_runtime_tickets,
            remember_restored_view=lambda ticket_id, kind, message_id, view: remembered.append(
                (ticket_id, kind, message_id, type(view).__name__)
            ),
        ),
        add_view=lambda view, message_id=None: calls.append((type(view).__name__, message_id)),
    )

    await RiseTicketBot._restore_views(fake_bot)

    assert calls == [("OpenTicketView", 111), ("CloseConfirmView", 333), ("ClosedTicketView", 222)]
    assert remembered == [
        ("open-1", "open", "111", "OpenTicketView"),
        ("open-1", "confirm", "333", "CloseConfirmView"),
        ("closed-1", "closed", "222", "ClosedTicketView"),
    ]


@pytest.mark.asyncio
async def test_reopen_recovers_when_db_state_is_open_but_runtime_is_closed(
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(transcript_service_module.discord, "TextChannel", FakeChannel)

    creator = FakePrincipal(42, "impresent#0")
    bot_member = FakePrincipal(999, "Ticket Tool#6207")
    ticket_channel = FakeChannel(555, "закрытый-5000", topic="rise-ticket:report:5000", bot_author=bot_member)
    ticket_channel.seed_message(FakeMessage(ticket_channel, 111, author=bot_member, embed=None, view=None))
    ticket_channel.seed_message(
        FakeMessage(ticket_channel, 222, author=bot_member, embed=TicketService(SimpleNamespace(), None)._closed_state_embed(), view=ClosedTicketView("ticket-1", SimpleNamespace()))
    )

    guild = FakeGuild(ticket_channel, creator, bot_member)
    dm_channel = FakeChannel(7777, "dm-42", bot_author=bot_member)
    bot = FakeBot(guild, creator, bot_member, dm_channel)
    service = TicketService(bot, session_factory)
    bot.ticket_service = service
    bot.transcript_service = TranscriptService(bot)
    ticket_channel.overwrites[creator] = discord.PermissionOverwrite(view_channel=False)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        async with session_factory() as session:
            session.add(
                _make_ticket_row(
                    state="open",
                    closed_message_id="222",
                )
            )
            await session.commit()

        await service.reopen_ticket("ticket-1")
        reopened = await _load_ticket(session_factory)

        assert reopened.state == "open"
        assert reopened.closed_message_id is None
        assert ticket_channel.name == "report-тикет-5000"
        assert ticket_channel.overwrites[creator].view_channel is True
        assert len(_open_control_messages(ticket_channel)) == 1
        assert _closed_notice_messages(ticket_channel) == []
        assert _closed_control_messages(ticket_channel) == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_close_confirmation_buttons_survive_restart_and_confirm_close(
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(transcript_service_module.discord, "TextChannel", FakeChannel)

    creator = FakePrincipal(42, "impresent#0")
    bot_member = FakePrincipal(999, "Ticket Tool#6207")
    ticket_channel = FakeChannel(555, "report-Ñ‚Ð¸ÐºÐµÑ‚-5000", topic="rise-ticket:report:5000", bot_author=bot_member)
    transcript_channel = FakeChannel(int(REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID), "transcripts-report", bot_author=bot_member)
    dm_channel = FakeChannel(7777, "dm-42", bot_author=bot_member)
    action_message = ticket_channel.seed_message(
        FakeMessage(ticket_channel, 111, author=bot_member, embed=None, view=OpenTicketView("ticket-1", SimpleNamespace()))
    )
    ticket_channel.seed_message(FakeMessage(ticket_channel, 112, author=creator, content="confirm restart"))

    guild = FakeGuild(ticket_channel, creator, bot_member)
    guild.add_channel(transcript_channel)
    bot = FakeBot(guild, creator, bot_member, dm_channel)
    service = TicketService(bot, session_factory)
    bot.ticket_service = service
    bot.transcript_service = TranscriptService(bot)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        async with session_factory() as session:
            session.add(_make_ticket_row())
            await session.commit()

        confirm_message_id = await service.show_close_confirmation("ticket-1")
        await RiseTicketBot._restore_views(bot)

        restored_view = bot.views_by_message_id[int(confirm_message_id)]
        assert isinstance(restored_view, CloseConfirmView)
        confirm_message = ticket_channel._messages[int(confirm_message_id)]

        interaction = _FakeInteraction(user=creator, message=confirm_message)
        await restored_view.children[0].callback(interaction)

        closed = await _load_ticket(session_factory)
        assert closed.state == "closed"
        assert closed.close_confirm_message_id is None
        assert confirm_message.deleted is True
        assert action_message.view is None
        assert len(_closed_control_messages(ticket_channel)) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_close_confirmation_buttons_survive_restart_and_cancel(
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannel)
    monkeypatch.setattr(transcript_service_module.discord, "TextChannel", FakeChannel)

    creator = FakePrincipal(42, "impresent#0")
    bot_member = FakePrincipal(999, "Ticket Tool#6207")
    ticket_channel = FakeChannel(555, "report-Ñ‚Ð¸ÐºÐµÑ‚-5000", topic="rise-ticket:report:5000", bot_author=bot_member)
    dm_channel = FakeChannel(7777, "dm-42", bot_author=bot_member)
    ticket_channel.seed_message(
        FakeMessage(ticket_channel, 111, author=bot_member, embed=None, view=OpenTicketView("ticket-1", SimpleNamespace()))
    )

    guild = FakeGuild(ticket_channel, creator, bot_member)
    bot = FakeBot(guild, creator, bot_member, dm_channel)
    service = TicketService(bot, session_factory)
    bot.ticket_service = service
    bot.transcript_service = TranscriptService(bot)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        async with session_factory() as session:
            session.add(_make_ticket_row())
            await session.commit()

        confirm_message_id = await service.show_close_confirmation("ticket-1")
        await RiseTicketBot._restore_views(bot)

        restored_view = bot.views_by_message_id[int(confirm_message_id)]
        assert isinstance(restored_view, CloseConfirmView)
        confirm_message = ticket_channel._messages[int(confirm_message_id)]

        interaction = _FakeInteraction(user=creator, message=confirm_message)
        await restored_view.children[1].callback(interaction)

        ticket = await _load_ticket(session_factory)
        assert ticket.state == "open"
        assert ticket.close_confirm_message_id is None
        assert confirm_message.deleted is True
        assert len(_open_control_messages(ticket_channel)) == 1
        assert _closed_control_messages(ticket_channel) == []
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_first_close_button_callback_supports_confirmation_messages_without_view_attribute(
    db_url: str,
    monkeypatch: pytest.MonkeyPatch,
):
    engine, session_factory = build_engine(db_url)
    monkeypatch.setattr(ticket_service_module.discord, "TextChannel", FakeChannelWithoutMessageView)
    monkeypatch.setattr(transcript_service_module.discord, "TextChannel", FakeChannelWithoutMessageView)

    creator = FakePrincipal(42, "impresent#0")
    bot_member = FakePrincipal(999, "Ticket Tool#6207")
    ticket_channel = FakeChannelWithoutMessageView(
        555,
        "report-тикет-5000",
        topic="rise-ticket:report:5000",
        bot_author=bot_member,
    )
    dm_channel = FakeChannelWithoutMessageView(7777, "dm-42", bot_author=bot_member)
    ticket_channel.seed_message(
        FakeMessage(ticket_channel, 111, author=bot_member, embed=None, view=OpenTicketView("ticket-1", SimpleNamespace()))
    )

    guild = FakeGuild(ticket_channel, creator, bot_member)
    bot = FakeBot(guild, creator, bot_member, dm_channel)
    service = TicketService(bot, session_factory)
    bot.ticket_service = service
    bot.transcript_service = TranscriptService(bot)

    try:
        await init_db(engine)
        await service.ensure_schema_defaults("10")
        async with session_factory() as session:
            session.add(_make_ticket_row())
            await session.commit()

        open_view = OpenTicketView("ticket-1", service)
        button = open_view.children[0]

        first_interaction = _FakeInteraction(user=creator)
        await button.callback(first_interaction)
        first_ticket = await _load_ticket(session_factory)
        first_confirm_id = first_ticket.close_confirm_message_id

        assert first_interaction.sent_payloads == []
        assert first_confirm_id is not None
        assert not hasattr(ticket_channel._messages[int(first_confirm_id)], "view")

        second_interaction = _FakeInteraction(user=creator)
        await button.callback(second_interaction)
        second_ticket = await _load_ticket(session_factory)
        second_confirm_id = second_ticket.close_confirm_message_id

        assert second_interaction.sent_payloads == []
        assert second_confirm_id is not None
        assert second_confirm_id != first_confirm_id
        assert ticket_channel._messages[int(first_confirm_id)].deleted is True
        active_confirms = [
            message
            for message in ticket_channel.active_messages
            if service._is_close_confirmation_message(message, "ticket-1")
        ]
        assert len(active_confirms) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_first_close_button_callback_hides_internal_exception_text() -> None:
    creator = FakePrincipal(42, "impresent#0")
    open_view = OpenTicketView("ticket-1", _FailingCloseConfirmationService())
    button = open_view.children[0]
    interaction = _FakeInteraction(user=creator)

    await button.callback(interaction)

    assert len(interaction.sent_payloads) == 1
    _, kwargs = interaction.sent_payloads[0]
    assert kwargs["content"] == CLOSE_CONFIRM_OPEN_FAILED_TEXT
    assert "Message' object has no attribute 'view'" not in kwargs["content"]
    assert kwargs["ephemeral"] is True
