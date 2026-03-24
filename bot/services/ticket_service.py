"""Hardcoded ticket runtime for the single-server RISE bot."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime

import discord
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from bot.core.rise_constants import (
    ACTION_NOTICE_COLOR,
    AUDIT_REASON_CHANGE_GROUP,
    AUDIT_REASON_CLOSE_TICKET,
    AUDIT_REASON_CREATE_TICKET,
    AUDIT_REASON_DELETE_TICKET,
    AUDIT_REASON_RENAME_TICKET,
    AUDIT_REASON_REOPEN_TICKET,
    AUDIT_REASON_SYNC_CLOSED,
    AUDIT_REASON_SYNC_OPEN,
    BRAND_IMAGE_URL,
    BOT_NOT_READY_TEXT,
    CLOSED_CHANNEL_PREFIX,
    CLOSE_CONFIRM_QUESTION_TEXT,
    CLOSE_NOTICE_TEMPLATE,
    CLOSED_STATE_BLOCK_TEXT,
    EMPTY_CHANNEL_NAME_TEXT,
    GUILD_NOT_FOUND_TEXT,
    MAX_OPEN_TICKETS_PER_USER,
    MAX_TOTAL_TICKETS_PER_USER,
    NEUTRAL_BLOCK_COLOR,
    OPEN_TICKET_LIMIT_TEXT,
    OPEN_CONTROL_RESTORE_FAILED_TEXT,
    PARTICIPANTS_NOT_FOUND_TEXT,
    SUMMARY_FIELD_CATEGORY,
    SUMMARY_FIELD_CREATOR,
    SUMMARY_FIELD_PARTICIPANTS,
    SUMMARY_FIELD_TICKET_NAME,
    TICKET_CHANNEL_ONLY_TEXT,
    TICKET_CHANNEL_NOT_FOUND_TEXT,
    TICKET_ALREADY_IN_CATEGORY_TEXT,
    STAFF_ROLE_IDS,
    TICKET_ALREADY_CLOSED_TEXT,
    TICKET_ALREADY_OPEN_TEXT,
    TICKET_EMBED_FOOTER,
    TICKET_NOT_FOUND_TEXT,
    TICKET_SPECS,
    TOTAL_TICKET_LIMIT_TEXT,
    TRANSCRIPT_SENT_TEMPLATE,
    TRANSCRIPT_STATUS_SAVING,
    TRANSCRIPT_STATUS_UPDATED,
    get_all_effective_access_role_ids,
    get_category_id_for_ticket_type,
    get_ping_role_ids,
    TicketSpec,
)
from bot.db.models import CounterModel, GuildModel, TicketModel


_UNSET = object()


@dataclass(slots=True)
class TicketRecord:
    id: str
    guild_id: str
    number: int
    type: str
    creator_id: str
    channel_id: str
    state: str
    created_at: datetime
    action_message_id: str | None = None
    close_confirm_message_id: str | None = None
    close_notice_message_id: str | None = None
    close_progress_message_id: str | None = None
    close_result_message_id: str | None = None
    closed_message_id: str | None = None
    transcript_channel_id: str | None = None
    transcript_message_id: str | None = None
    dm_channel_id: str | None = None
    dm_message_id: str | None = None


@dataclass(slots=True)
class TranscriptParticipant:
    user_id: str
    user_name: str
    avatar_url: str | None
    message_count: int


@dataclass(slots=True)
class TranscriptPayload:
    filename: str
    destination_channel_id: str
    participants: list[TranscriptParticipant]
    total_messages: int
    channel_name: str
    category_name: str | None
    creator_name: str
    creator_avatar_url: str | None


@dataclass(slots=True)
class TranscriptSyncResult:
    payload: TranscriptPayload
    transcript_channel_id: str
    transcript_message_id: str | None
    dm_channel_id: str | None
    dm_message_id: str | None
    refreshed: bool


@dataclass(slots=True)
class TicketUiSnapshot:
    open_control_message_ids: list[str]
    close_confirm_message_ids: list[str]
    closed_state_message_ids: list[str]
    close_status_message_ids: list[str]


class TicketService:
    def __init__(self, bot: discord.Client, session_factory: async_sessionmaker) -> None:
        self.bot = bot
        self.session_factory = session_factory
        self._ticket_locks: dict[str, asyncio.Lock] = {}
        self._message_views: dict[str, discord.ui.View] = {}
        self._ticket_view_messages: dict[tuple[str, str], str] = {}

    async def ensure_schema_defaults(self, guild_id: str) -> None:
        async with self.session_factory() as session:
            guild = await session.get(GuildModel, guild_id)
            if guild is None:
                session.add(GuildModel(id=guild_id))
            for key, spec in TICKET_SPECS.items():
                counter = await session.get(CounterModel, key)
                if counter is None:
                    session.add(CounterModel(key=key, value=spec.counter_start))
            await session.commit()

    async def list_tickets(self) -> list[TicketRecord]:
        async with self.session_factory() as session:
            rows = (await session.execute(select(TicketModel))).scalars().all()
            return [self._row_to_ticket(row) for row in rows]

    async def restore_runtime_tickets(self) -> list[TicketRecord]:
        tickets = await self.remove_missing_tickets()
        restored: list[TicketRecord] = []
        for ticket in tickets:
            restored.append(await self.reconcile_ticket_runtime(ticket))
        return restored

    async def find_ticket_by_channel(self, guild_id: str, channel_id: str) -> TicketRecord:
        async with self.session_factory() as session:
            row = (
                await session.execute(
                    select(TicketModel).where(
                        TicketModel.guild_id == guild_id,
                        TicketModel.channel_id == channel_id,
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                raise ValueError(TICKET_CHANNEL_ONLY_TEXT)
            return self._row_to_ticket(row)

    async def get_ticket(self, ticket_id: str) -> TicketRecord:
        async with self.session_factory() as session:
            row = await session.get(TicketModel, ticket_id)
            if row is None:
                raise ValueError(TICKET_NOT_FOUND_TEXT)
            return self._row_to_ticket(row)

    async def create_ticket(
        self,
        guild_id: str,
        creator: discord.Member | discord.User,
        ticket_type: str,
        answers: list[tuple[str, str]],
    ) -> TicketRecord:
        spec = TICKET_SPECS[ticket_type]
        await self.ensure_schema_defaults(guild_id)
        await self._enforce_ticket_limits(guild_id, str(creator.id))
        number = await self._next_counter(ticket_type)
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)

        creator_member = creator if isinstance(creator, discord.Member) else guild.get_member(creator.id)
        if creator_member is None:
            creator_member = await guild.fetch_member(creator.id)
        if guild.me is None:
            raise ValueError(BOT_NOT_READY_TEXT)

        overwrites = self._build_ticket_overwrites(guild, creator_member, spec, state="open")

        category_id = get_category_id_for_ticket_type(ticket_type)
        category = guild.get_channel(int(category_id))
        channel = await guild.create_text_channel(
            name=self._format_channel_name(spec, number),
            category=category if isinstance(category, discord.CategoryChannel) else None,
            topic=f"rise-ticket:{ticket_type}:{number}",
            overwrites=overwrites,
            reason=AUDIT_REASON_CREATE_TICKET,
        )

        async with self.session_factory() as session:
            row = TicketModel(
                guild_id=guild_id,
                number=number,
                type=ticket_type,
                creator_id=str(creator.id),
                channel_id=str(channel.id),
                state="open",
            )
            session.add(row)
            await session.commit()
            await session.refresh(row)

        ticket = self._row_to_ticket(row)
        await channel.send(self._mention_message(ticket, spec))
        await channel.send(embed=self._ticket_embed(spec))
        action_message = await channel.send(embed=self._answers_embed(answers), view=self._open_view(ticket.id))

        async with self.session_factory() as session:
            stored = await session.get(TicketModel, ticket.id)
            if stored is not None:
                stored.action_message_id = str(action_message.id)
                await session.commit()
                await session.refresh(stored)
                return self._row_to_ticket(stored)
        return ticket

    async def show_close_confirmation(self, ticket_id: str) -> str:
        async with self._ticket_lock(ticket_id):
            ticket = await self.reconcile_ticket_runtime(ticket_id)
            if ticket.state == "closed":
                raise ValueError(TICKET_ALREADY_CLOSED_TEXT)
            guild = self.bot.get_guild(int(ticket.guild_id))
            if guild is None:
                raise ValueError(GUILD_NOT_FOUND_TEXT)
            channel = guild.get_channel(int(ticket.channel_id))
            if not isinstance(channel, discord.TextChannel):
                raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)

            await self._clear_close_confirmation_impl(channel, ticket)
            confirm_view = self._close_confirm_view(ticket.id)
            message = await channel.send(
                content=self._close_confirm_question_text(),
                view=confirm_view,
            )
            tracked_id = str(message.id)
            await self._update_ticket_fields(ticket.id, close_confirm_message_id=tracked_id)
            self._remember_view(ticket.id, "confirm", tracked_id, confirm_view)
            return tracked_id

    async def cancel_close_confirmation(self, ticket_id: str, message_id: str | None = None) -> None:
        async with self._ticket_lock(ticket_id):
            ticket = await self.get_ticket(ticket_id)
            guild = self.bot.get_guild(int(ticket.guild_id))
            channel = guild.get_channel(int(ticket.channel_id)) if guild is not None else None
            await self._clear_close_confirmation_impl(channel, ticket, message_id=message_id)

    async def confirm_close_ticket(self, ticket_id: str, closed_by: discord.abc.User | None = None, *, message_id: str | None = None) -> None:
        async with self._ticket_lock(ticket_id):
            ticket = await self.reconcile_ticket_runtime(ticket_id)
            guild = self.bot.get_guild(int(ticket.guild_id))
            channel = guild.get_channel(int(ticket.channel_id)) if guild is not None else None
            await self._clear_close_confirmation_impl(channel, ticket, message_id=message_id)
            ticket = await self.reconcile_ticket_runtime(ticket.id)
            if ticket.state == "closed":
                raise ValueError(TICKET_ALREADY_CLOSED_TEXT)
            await self._close_ticket_impl(ticket)

    async def close_ticket(self, ticket_id: str, closed_by: discord.abc.User | None = None) -> None:
        async with self._ticket_lock(ticket_id):
            ticket = await self.reconcile_ticket_runtime(ticket_id)
            if ticket.state == "closed":
                raise ValueError(TICKET_ALREADY_CLOSED_TEXT)
            await self._close_ticket_impl(ticket)

    async def reopen_ticket(self, ticket_id: str) -> None:
        async with self._ticket_lock(ticket_id):
            ticket = await self.reconcile_ticket_runtime(ticket_id)
            if ticket.state == "open":
                raise ValueError(TICKET_ALREADY_OPEN_TEXT)
            await self._reopen_ticket_impl(ticket)

    async def delete_ticket(self, ticket_id: str) -> None:
        ticket = await self.get_ticket(ticket_id)
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is not None:
            channel = guild.get_channel(int(ticket.channel_id))
            if isinstance(channel, discord.TextChannel):
                await channel.delete(reason=AUDIT_REASON_DELETE_TICKET)
        async with self.session_factory() as session:
            await session.execute(delete(TicketModel).where(TicketModel.id == ticket.id))
            await session.commit()

    async def add_member(self, ticket_id: str, member: discord.Member) -> None:
        ticket = await self.get_ticket(ticket_id)
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)
        await channel.set_permissions(
            member,
            overwrite=discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
                embed_links=True,
            ),
        )

    async def remove_member(self, ticket_id: str, member: discord.Member) -> None:
        ticket = await self.get_ticket(ticket_id)
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)
        await channel.set_permissions(member, overwrite=discord.PermissionOverwrite(view_channel=False))

    async def change_ticket_group(self, ticket_id: str, target_type: str) -> TicketRecord:
        async with self._ticket_lock(ticket_id):
            ticket = await self.reconcile_ticket_runtime(ticket_id)
            if ticket.type == target_type:
                raise ValueError(TICKET_ALREADY_IN_CATEGORY_TEXT)
            return await self._change_ticket_group_impl(ticket, target_type)

    async def rename_ticket(self, ticket_id: str, new_name: str) -> None:
        cleaned = new_name.strip().lower().replace(" ", "-")[:90]
        if not cleaned:
            raise ValueError(EMPTY_CHANNEL_NAME_TEXT)
        ticket = await self.get_ticket(ticket_id)
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)
        await channel.edit(name=cleaned, reason=AUDIT_REASON_RENAME_TICKET)

    async def remove_missing_tickets(self) -> list[TicketRecord]:
        tickets = await self.list_tickets()
        alive: list[TicketRecord] = []
        async with self.session_factory() as session:
            for ticket in tickets:
                guild = self.bot.get_guild(int(ticket.guild_id))
                if guild is None or guild.get_channel(int(ticket.channel_id)) is None:
                    await session.execute(delete(TicketModel).where(TicketModel.id == ticket.id))
                else:
                    alive.append(ticket)
            await session.commit()
        return alive

    def _ticket_lock(self, ticket_id: str) -> asyncio.Lock:
        return self._ticket_locks.setdefault(ticket_id, asyncio.Lock())

    def remember_restored_view(self, ticket_id: str, kind: str, message_id: str | None, view: discord.ui.View) -> None:
        if not message_id:
            return
        self._remember_view(ticket_id, kind, message_id, view)

    async def reconcile_ticket_runtime(self, ticket: TicketRecord | str) -> TicketRecord:
        if isinstance(ticket, str):
            ticket = await self.get_ticket(ticket)

        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            return ticket
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            return ticket
        return await self._reconcile_ticket_state(ticket, guild, channel)

    async def _close_ticket_impl(self, ticket: TicketRecord) -> None:
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)

        await self._clear_close_confirmation_impl(channel, ticket)
        ticket = await self._update_ticket_fields(
            ticket.id,
            state="closed",
            close_confirm_message_id=None,
            close_notice_message_id=None,
            close_progress_message_id=None,
            close_result_message_id=None,
            closed_message_id=None,
        )

        await self._cleanup_ticket_ui(channel, ticket, keep_action_message_id=ticket.action_message_id)
        close_notice = await channel.send(embed=self._status_embed(0xF1C40F, self._close_notice_text(ticket.creator_id)))
        saving_message = await channel.send(embed=self._status_embed(0xF1C40F, TRANSCRIPT_STATUS_SAVING))
        await self._set_message_view(channel, ticket.action_message_id, None)
        transcript = await self.bot.transcript_service.export(ticket)
        try:
            await saving_message.delete()
        except discord.HTTPException:
            pass

        close_result_text = (
            TRANSCRIPT_STATUS_UPDATED
            if transcript.refreshed
            else TRANSCRIPT_SENT_TEMPLATE.format(creator_id=ticket.creator_id)
        )
        close_result = await channel.send(embed=self._status_embed(0x2ECC71, close_result_text))
        creator = await self._resolve_creator_member(guild, ticket.creator_id)
        await self._set_permissions_if_needed(channel, creator, self._closed_creator_overwrite())
        closed_message_id = await self._ensure_closed_state_message(channel, ticket.id, ticket.closed_message_id)
        await self._cleanup_ticket_ui(
            channel,
            ticket,
            keep_closed_message_id=closed_message_id,
            keep_close_status_message_ids={str(close_notice.id), str(close_result.id)},
        )
        await self._edit_channel_name_if_needed(
            channel,
            self._runtime_channel_name(TICKET_SPECS[ticket.type], ticket.number, state="closed"),
            reason=AUDIT_REASON_CLOSE_TICKET,
        )

        await self._update_ticket_fields(
            ticket.id,
            state="closed",
            close_notice_message_id=str(close_notice.id),
            close_progress_message_id=str(saving_message.id),
            close_result_message_id=str(close_result.id),
            closed_message_id=closed_message_id,
            transcript_channel_id=transcript.transcript_channel_id,
            transcript_message_id=transcript.transcript_message_id,
            dm_channel_id=transcript.dm_channel_id,
            dm_message_id=transcript.dm_message_id,
        )

    async def _reopen_ticket_impl(self, ticket: TicketRecord) -> None:
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)

        await self._clear_close_confirmation_impl(channel, ticket)
        ticket = await self._update_ticket_fields(
            ticket.id,
            state="open",
            close_confirm_message_id=None,
            close_notice_message_id=None,
            close_progress_message_id=None,
            close_result_message_id=None,
            closed_message_id=None,
        )
        spec = TICKET_SPECS[ticket.type]
        creator = await self._resolve_creator_member(guild, ticket.creator_id)
        await self._set_permissions_if_needed(channel, creator, self._open_creator_overwrite())
        await self._cleanup_ticket_ui(channel, ticket)
        action_message_id = await self._ensure_open_action_message(channel, ticket.id, ticket.action_message_id)
        await self._cleanup_ticket_ui(channel, ticket, keep_action_message_id=action_message_id)
        await self._edit_channel_name_if_needed(
            channel,
            self._runtime_channel_name(spec, ticket.number, state="open"),
            reason=AUDIT_REASON_REOPEN_TICKET,
        )

        await self._update_ticket_fields(
            ticket.id,
            state="open",
            action_message_id=action_message_id,
            close_notice_message_id=None,
            close_progress_message_id=None,
            close_result_message_id=None,
            closed_message_id=None,
        )

    async def _change_ticket_group_impl(self, ticket: TicketRecord, target_type: str) -> TicketRecord:
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)

        spec = TICKET_SPECS[target_type]
        number = await self._next_counter(target_type)
        creator = await self._resolve_creator_member(guild, ticket.creator_id)
        category = guild.get_channel(int(get_category_id_for_ticket_type(target_type)))
        overwrites = self._build_ticket_overwrites(
            guild,
            creator,
            spec,
            state=ticket.state,
            existing_overwrites=channel.overwrites,
        )
        await self._edit_channel_if_needed(
            channel,
            name=self._runtime_channel_name(spec, number, state=ticket.state),
            topic=f"rise-ticket:{target_type}:{number}",
            category=category if isinstance(category, discord.CategoryChannel) else None,
            overwrites=overwrites,
            reason=AUDIT_REASON_CHANGE_GROUP,
        )
        updated = await self._update_ticket_fields(ticket.id, type=target_type, number=number)
        return await self.reconcile_ticket_runtime(updated)

    async def _update_ticket_fields(self, ticket_id: str, **fields) -> TicketRecord:
        async with self.session_factory() as session:
            row = await session.get(TicketModel, ticket_id)
            if row is None:
                raise ValueError(TICKET_NOT_FOUND_TEXT)
            for key, value in fields.items():
                setattr(row, key, value)
            await session.commit()
            await session.refresh(row)
            return self._row_to_ticket(row)

    async def _reconcile_ticket_state(
        self,
        ticket: TicketRecord,
        guild: discord.Guild,
        channel: discord.TextChannel,
    ) -> TicketRecord:
        spec = TICKET_SPECS[ticket.type]
        creator = await self._resolve_creator_member(guild, ticket.creator_id)
        ui = await self._scan_ticket_ui(channel, ticket)
        actual_state = self._detect_runtime_state(ticket, channel, creator, spec, ui)
        if actual_state != ticket.state:
            ticket = await self._update_ticket_fields(ticket.id, state=actual_state)

        if actual_state == "open":
            action_message_id = await self._ensure_open_action_message(
                channel,
                ticket.id,
                ticket.action_message_id,
                candidates=ui.open_control_message_ids,
            )
            close_confirm_message_id = await self._ensure_close_confirmation_message(
                channel,
                ticket.id,
                ticket.close_confirm_message_id,
                candidates=ui.close_confirm_message_ids,
            )
            await self._cleanup_ticket_ui(
                channel,
                ticket,
                keep_action_message_id=action_message_id,
                keep_close_confirm_message_id=close_confirm_message_id,
            )
            await self._set_permissions_if_needed(channel, creator, self._open_creator_overwrite())
            await self._edit_channel_name_if_needed(
                channel,
                self._runtime_channel_name(spec, ticket.number, state="open"),
                reason=AUDIT_REASON_SYNC_OPEN,
            )
            return await self._update_ticket_fields(
                ticket.id,
                state="open",
                action_message_id=action_message_id,
                close_confirm_message_id=close_confirm_message_id,
                close_notice_message_id=None,
                close_progress_message_id=None,
                close_result_message_id=None,
                closed_message_id=None,
            )

        await self._clear_close_confirmation_impl(channel, ticket)
        closed_message_id = await self._ensure_closed_state_message(
            channel,
            ticket.id,
            ticket.closed_message_id,
            candidates=ui.closed_state_message_ids,
        )
        await self._set_message_view(channel, ticket.action_message_id, None)
        await self._cleanup_ticket_ui(channel, ticket, keep_closed_message_id=closed_message_id)
        await self._set_permissions_if_needed(channel, creator, self._closed_creator_overwrite())
        await self._edit_channel_name_if_needed(
            channel,
            self._runtime_channel_name(spec, ticket.number, state="closed"),
            reason=AUDIT_REASON_SYNC_CLOSED,
        )
        return await self._update_ticket_fields(
            ticket.id,
            state="closed",
            close_confirm_message_id=None,
            closed_message_id=closed_message_id,
        )

    def _detect_runtime_state(
        self,
        ticket: TicketRecord,
        channel: discord.TextChannel,
        creator: discord.Member | None,
        spec: TicketSpec,
        ui: TicketUiSnapshot,
    ) -> str:
        open_name = self._runtime_channel_name(spec, ticket.number, state="open")
        closed_name = self._runtime_channel_name(spec, ticket.number, state="closed")
        creator_view = self._current_view_access(channel, creator)

        if creator_view is False:
            return "closed"
        if ui.closed_state_message_ids:
            return "closed"
        if channel.name == closed_name and not ui.open_control_message_ids:
            return "closed"
        if creator_view is True and ui.open_control_message_ids:
            return "open"
        if channel.name == open_name and ui.open_control_message_ids:
            return "open"

        has_closed_markers = channel.name == closed_name
        has_open_markers = bool(ui.open_control_message_ids) or channel.name == open_name or creator_view is True

        if ticket.state == "open" and has_closed_markers and not has_open_markers:
            return "closed"
        if ticket.state == "closed" and has_open_markers and not has_closed_markers:
            return "open"
        if has_closed_markers and not has_open_markers:
            return "closed"
        if has_open_markers and not has_closed_markers:
            return "open"
        return ticket.state

    async def _scan_ticket_ui(self, channel: discord.TextChannel, ticket: TicketRecord) -> TicketUiSnapshot:
        open_ids: list[str] = []
        confirm_ids: list[str] = []
        closed_ids: list[str] = []
        status_ids: list[str] = []
        if hasattr(channel, "history"):
            async for message in channel.history(limit=100, oldest_first=False):
                message_id = str(message.id)
                if self._is_open_control_message(message, ticket.id):
                    open_ids.append(message_id)
                if self._is_close_confirmation_message(message, ticket.id):
                    confirm_ids.append(message_id)
                if self._is_closed_state_message(message, ticket.id):
                    closed_ids.append(message_id)
                if self._is_close_status_message(message, ticket):
                    status_ids.append(message_id)
        else:
            messages = list(getattr(channel, "active_messages", [])) or list(getattr(channel, "_ordered_messages", []))
            for message in reversed(messages[-100:]):
                message_id = str(message.id)
                if self._is_open_control_message(message, ticket.id):
                    open_ids.append(message_id)
                if self._is_close_confirmation_message(message, ticket.id):
                    confirm_ids.append(message_id)
                if self._is_closed_state_message(message, ticket.id):
                    closed_ids.append(message_id)
                if self._is_close_status_message(message, ticket):
                    status_ids.append(message_id)
        return TicketUiSnapshot(
            open_control_message_ids=open_ids,
            close_confirm_message_ids=confirm_ids,
            closed_state_message_ids=closed_ids,
            close_status_message_ids=status_ids,
        )

    async def _next_counter(self, key: str) -> int:
        async with self.session_factory() as session:
            counter = await session.get(CounterModel, key)
            if counter is None:
                counter = CounterModel(key=key, value=TICKET_SPECS[key].counter_start)
                session.add(counter)
                await session.flush()
            value = counter.value
            counter.value += 1
            await session.commit()
            return value

    async def _enforce_ticket_limits(self, guild_id: str, creator_id: str) -> None:
        async with self.session_factory() as session:
            open_count = await session.scalar(
                select(func.count(TicketModel.id)).where(
                    TicketModel.guild_id == guild_id,
                    TicketModel.creator_id == creator_id,
                    TicketModel.state == "open",
                )
            )
            if (open_count or 0) >= MAX_OPEN_TICKETS_PER_USER:
                raise ValueError(OPEN_TICKET_LIMIT_TEXT)

            total_count = await session.scalar(
                select(func.count(TicketModel.id)).where(
                    TicketModel.guild_id == guild_id,
                    TicketModel.creator_id == creator_id,
                )
            )
            if (total_count or 0) >= MAX_TOTAL_TICKETS_PER_USER:
                raise ValueError(TOTAL_TICKET_LIMIT_TEXT)

    def _row_to_ticket(self, row: TicketModel) -> TicketRecord:
        return TicketRecord(
            id=row.id,
            guild_id=row.guild_id,
            number=row.number,
            type=row.type,
            creator_id=row.creator_id,
            channel_id=row.channel_id,
            state=row.state,
            action_message_id=row.action_message_id,
            close_confirm_message_id=row.close_confirm_message_id,
            close_notice_message_id=row.close_notice_message_id,
            close_progress_message_id=row.close_progress_message_id,
            close_result_message_id=row.close_result_message_id,
            closed_message_id=row.closed_message_id,
            transcript_channel_id=row.transcript_channel_id,
            transcript_message_id=row.transcript_message_id,
            dm_channel_id=row.dm_channel_id,
            dm_message_id=row.dm_message_id,
            created_at=row.created_at,
        )

    def _format_channel_name(self, spec: TicketSpec, number: int) -> str:
        if spec.channel_number_width:
            return f"{spec.channel_prefix}{number:0{spec.channel_number_width}d}"
        return f"{spec.channel_prefix}{number}"

    def _runtime_channel_name(self, spec: TicketSpec, number: int, *, state: str) -> str:
        if state == "closed":
            return f"{CLOSED_CHANNEL_PREFIX}{number}"
        return self._format_channel_name(spec, number)

    async def _resolve_creator_member(self, guild: discord.Guild, creator_id: str) -> discord.Member | None:
        member = guild.get_member(int(creator_id))
        if member is not None:
            return member
        try:
            return await guild.fetch_member(int(creator_id))
        except (discord.NotFound, discord.HTTPException, discord.Forbidden):
            return None

    def _build_ticket_overwrites(
        self,
        guild: discord.Guild,
        creator: discord.Member | None,
        spec: TicketSpec,
        *,
        state: str,
        existing_overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] | None = None,
    ) -> dict[discord.abc.Snowflake, discord.PermissionOverwrite]:
        bot_member = guild.me
        if bot_member is None:
            raise ValueError(BOT_NOT_READY_TEXT)

        overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] = {}
        for target, overwrite in (existing_overwrites or {}).items():
            if target == guild.default_role:
                continue
            target_id = getattr(target, "id", None)
            if creator is not None and target_id == creator.id:
                continue
            if target_id == bot_member.id:
                continue
            if target_id is not None and str(target_id) in STAFF_ROLE_IDS:
                continue
            overwrites[target] = overwrite

        overwrites[guild.default_role] = discord.PermissionOverwrite(view_channel=False)
        overwrites[bot_member] = discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            manage_channels=True,
            manage_permissions=True,
            embed_links=True,
            attach_files=True,
        )
        if creator is not None:
            overwrites[creator] = (
                self._open_creator_overwrite() if state == "open" else self._closed_creator_overwrite()
            )
        for role_id in get_all_effective_access_role_ids(spec.key):
            role = guild.get_role(int(role_id))
            if role is not None:
                overwrites[role] = self._staff_overwrite()
        return overwrites

    async def _delete_tracked_message(
        self,
        channel: discord.abc.Messageable | None,
        message_id: str | None,
    ) -> bool:
        if channel is None or not message_id:
            return False
        try:
            message = await channel.fetch_message(int(message_id))
        except (ValueError, AttributeError, discord.NotFound, discord.Forbidden, discord.HTTPException):
            self._forget_view(message_id)
            return False
        try:
            await message.delete()
            self._forget_view(message_id)
            return True
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            self._forget_view(message_id)
            return False

    async def _set_message_view(
        self,
        channel: discord.abc.Messageable | None,
        message_id: str | None,
        view: discord.ui.View | None,
    ) -> bool:
        if channel is None or not message_id:
            return False
        try:
            message = await channel.fetch_message(int(message_id))
        except (ValueError, AttributeError, discord.NotFound, discord.Forbidden, discord.HTTPException):
            if view is None:
                self._forget_view(message_id)
            return False
        try:
            await message.edit(view=view)
            if view is None:
                self._forget_view(message_id)
            return True
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            if view is None:
                self._forget_view(message_id)
            return False

    def _remember_authoritative_message(self, ticket_id: str, kind: str, message_id: str) -> None:
        key = (ticket_id, kind)
        previous_message_id = self._ticket_view_messages.get(key)
        if previous_message_id and previous_message_id != message_id:
            self._forget_view(previous_message_id)
        self._ticket_view_messages[key] = message_id

    def _remember_view(
        self,
        ticket_id: str,
        kind: str,
        message_id: str,
        view: discord.ui.View,
    ) -> None:
        key = (ticket_id, kind)
        previous_message_id = self._ticket_view_messages.get(key)
        if previous_message_id and previous_message_id != message_id:
            self._forget_view(previous_message_id)

        existing = self._message_views.get(message_id)
        if existing is not None and existing is not view:
            existing.stop()

        self._ticket_view_messages[key] = message_id
        self._message_views[message_id] = view

    def _forget_view(self, message_id: str | None) -> None:
        if not message_id:
            return
        view = self._message_views.pop(message_id, None)
        if view is not None:
            view.stop()

        stale_keys = [key for key, current_message_id in self._ticket_view_messages.items() if current_message_id == message_id]
        for key in stale_keys:
            self._ticket_view_messages.pop(key, None)

    async def _delete_close_cycle_messages(self, channel: discord.abc.Messageable | None, ticket: TicketRecord) -> None:
        await self._delete_tracked_message(channel, ticket.close_notice_message_id)
        await self._delete_tracked_message(channel, ticket.close_progress_message_id)
        await self._delete_tracked_message(channel, ticket.close_result_message_id)

    async def _clear_close_confirmation_impl(
        self,
        channel: discord.abc.Messageable | None,
        ticket: TicketRecord,
        *,
        message_id: str | None = None,
    ) -> None:
        tracked_ids = {ticket.close_confirm_message_id, message_id}
        for current_id in tracked_ids:
            if current_id:
                if channel is None:
                    self._forget_view(current_id)
                else:
                    await self._delete_tracked_message(channel, current_id)
        await self._update_ticket_fields(ticket.id, close_confirm_message_id=None)

    async def _cleanup_ticket_ui(
        self,
        channel: discord.TextChannel,
        ticket: TicketRecord,
        *,
        keep_action_message_id: str | None = None,
        keep_close_confirm_message_id: str | None = None,
        keep_closed_message_id: str | None = None,
        keep_close_status_message_ids: set[str] | None = None,
    ) -> None:
        if hasattr(channel, "history"):
            iterator = channel.history(limit=100, oldest_first=False)
            async for message in iterator:
                message_id = str(message.id)
                if self._is_close_status_message(message, ticket) and message_id not in (keep_close_status_message_ids or set()):
                    await self._safe_delete_message(message)
                    continue
                if self._is_close_confirmation_message(message, ticket.id) and message_id != keep_close_confirm_message_id:
                    await self._safe_delete_message(message)
                    continue
                if self._is_closed_state_message(message, ticket.id) and message_id != keep_closed_message_id:
                    await self._safe_delete_message(message)
                    continue
                if self._is_open_control_message(message, ticket.id) and message_id != keep_action_message_id:
                    await self._safe_delete_message(message)
            return

        messages = list(getattr(channel, "active_messages", [])) or list(getattr(channel, "_ordered_messages", []))
        for message in reversed(messages[-100:]):
            message_id = str(message.id)
            if self._is_close_status_message(message, ticket) and message_id not in (keep_close_status_message_ids or set()):
                await self._safe_delete_message(message)
                continue
            if self._is_close_confirmation_message(message, ticket.id) and message_id != keep_close_confirm_message_id:
                await self._safe_delete_message(message)
                continue
            if self._is_closed_state_message(message, ticket.id) and message_id != keep_closed_message_id:
                await self._safe_delete_message(message)
                continue
            if self._is_open_control_message(message, ticket.id) and message_id != keep_action_message_id:
                await self._safe_delete_message(message)

    async def _safe_delete_message(self, message: discord.Message) -> bool:
        try:
            await message.delete()
            self._forget_view(str(message.id))
            return True
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            self._forget_view(str(message.id))
            return False

    def _is_close_status_message(self, message: discord.Message, ticket: TicketRecord) -> bool:
        if not getattr(message, "embeds", None):
            return False
        description = (message.embeds[0].description or "").strip()
        return description in {
            self._close_notice_text(ticket.creator_id),
            TRANSCRIPT_STATUS_SAVING,
            TRANSCRIPT_STATUS_UPDATED,
            TRANSCRIPT_SENT_TEMPLATE.format(creator_id=ticket.creator_id),
        }

    def _is_closed_state_message(self, message: discord.Message, ticket_id: str) -> bool:
        custom_ids = self._message_custom_ids(message)
        if f"rise:reopen:{ticket_id}" in custom_ids or f"rise:delete:{ticket_id}" in custom_ids:
            return True
        if not getattr(message, "embeds", None):
            return False
        description = message.embeds[0].description or ""
        return CLOSED_STATE_BLOCK_TEXT in description

    def _is_open_control_message(self, message: discord.Message, ticket_id: str) -> bool:
        return f"rise:close:{ticket_id}" in self._message_custom_ids(message)

    def _is_close_confirmation_message(self, message: discord.Message, ticket_id: str) -> bool:
        custom_ids = self._message_custom_ids(message)
        return (
            f"rise:close:yes:{ticket_id}" in custom_ids
            or f"rise:close:no:{ticket_id}" in custom_ids
        )

    def _message_custom_ids(self, message: discord.Message) -> set[str]:
        custom_ids: set[str] = set()
        view = getattr(message, "view", None)
        if view is not None:
            for child in getattr(view, "children", []):
                custom_id = getattr(child, "custom_id", None)
                if custom_id:
                    custom_ids.add(custom_id)
        for row in getattr(message, "components", []) or []:
            for child in getattr(row, "children", []) or []:
                custom_id = getattr(child, "custom_id", None)
                if custom_id:
                    custom_ids.add(custom_id)
        return custom_ids

    async def _ensure_open_action_message(
        self,
        channel: discord.TextChannel,
        ticket_id: str,
        action_message_id: str | None,
        *,
        candidates: list[str] | None = None,
    ) -> str:
        stored_message = await self._fetch_message(channel, action_message_id)
        if stored_message is not None and self._is_open_control_message(stored_message, ticket_id):
            tracked_id = str(action_message_id)
            self._remember_authoritative_message(ticket_id, "open", tracked_id)
            return tracked_id

        open_view = self._open_view(ticket_id)
        if await self._set_message_view(channel, action_message_id, open_view):
            tracked_id = str(action_message_id)
            self._remember_view(ticket_id, "open", tracked_id, open_view)
            return tracked_id
        for candidate_id in candidates or []:
            candidate_message = await self._fetch_message(channel, candidate_id)
            if candidate_message is not None and self._is_open_control_message(candidate_message, ticket_id):
                tracked_id = str(candidate_id)
                self._remember_authoritative_message(ticket_id, "open", tracked_id)
                return tracked_id
            if await self._set_message_view(channel, candidate_id, open_view):
                tracked_id = str(candidate_id)
                self._remember_view(ticket_id, "open", tracked_id, open_view)
                return tracked_id
        if not hasattr(channel, "send"):
            raise ValueError(OPEN_CONTROL_RESTORE_FAILED_TEXT)
        message = await channel.send(view=open_view)
        tracked_id = str(message.id)
        self._remember_view(ticket_id, "open", tracked_id, open_view)
        return tracked_id

    async def _ensure_close_confirmation_message(
        self,
        channel: discord.TextChannel,
        ticket_id: str,
        close_confirm_message_id: str | None,
        *,
        candidates: list[str] | None = None,
    ) -> str | None:
        if not close_confirm_message_id and not candidates:
            return None

        stored_message = await self._fetch_message(channel, close_confirm_message_id)
        if stored_message is not None and self._is_close_confirmation_message(stored_message, ticket_id):
            tracked_id = str(close_confirm_message_id)
            self._remember_authoritative_message(ticket_id, "confirm", tracked_id)
            return tracked_id

        confirm_view = self._close_confirm_view(ticket_id)
        if await self._set_message_view(channel, close_confirm_message_id, confirm_view):
            tracked_id = str(close_confirm_message_id)
            self._remember_view(ticket_id, "confirm", tracked_id, confirm_view)
            return tracked_id

        for candidate_id in candidates or []:
            candidate_message = await self._fetch_message(channel, candidate_id)
            if candidate_message is not None and self._is_close_confirmation_message(candidate_message, ticket_id):
                tracked_id = str(candidate_id)
                self._remember_authoritative_message(ticket_id, "confirm", tracked_id)
                return tracked_id
            if await self._edit_confirmation_message(channel, candidate_id, view=confirm_view):
                tracked_id = str(candidate_id)
                self._remember_view(ticket_id, "confirm", tracked_id, confirm_view)
                return tracked_id
        self._forget_view(close_confirm_message_id)
        return None

    async def _ensure_closed_state_message(
        self,
        channel: discord.TextChannel,
        ticket_id: str,
        closed_message_id: str | None,
        *,
        candidates: list[str] | None = None,
    ) -> str:
        stored_message = await self._fetch_message(channel, closed_message_id)
        if stored_message is not None and self._is_closed_state_message(stored_message, ticket_id):
            tracked_id = str(closed_message_id)
            self._remember_authoritative_message(ticket_id, "closed", tracked_id)
            return tracked_id

        closed_view = self._closed_view(ticket_id)
        closed_embed = self._closed_state_embed()
        if await self._edit_ticket_message(channel, closed_message_id, embed=closed_embed, view=closed_view):
            tracked_id = str(closed_message_id)
            self._remember_view(ticket_id, "closed", tracked_id, closed_view)
            return tracked_id
        for candidate_id in candidates or []:
            candidate_message = await self._fetch_message(channel, candidate_id)
            if candidate_message is not None and self._is_closed_state_message(candidate_message, ticket_id):
                tracked_id = str(candidate_id)
                self._remember_authoritative_message(ticket_id, "closed", tracked_id)
                return tracked_id
            if await self._edit_ticket_message(channel, candidate_id, embed=closed_embed, view=closed_view):
                tracked_id = str(candidate_id)
                self._remember_view(ticket_id, "closed", tracked_id, closed_view)
                return tracked_id
        message = await channel.send(embed=closed_embed, view=closed_view)
        tracked_id = str(message.id)
        self._remember_view(ticket_id, "closed", tracked_id, closed_view)
        return tracked_id

    async def _edit_ticket_message(
        self,
        channel: discord.abc.Messageable | None,
        message_id: str | None,
        *,
        embed: discord.Embed | None = None,
        view: discord.ui.View | None = None,
    ) -> bool:
        if channel is None or not message_id:
            return False
        try:
            message = await channel.fetch_message(int(message_id))
        except (ValueError, AttributeError, discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False
        try:
            await message.edit(embed=embed, view=view)
            return True
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False

    async def _edit_confirmation_message(
        self,
        channel: discord.abc.Messageable | None,
        message_id: str | None,
        *,
        view: discord.ui.View | None = None,
    ) -> bool:
        if channel is None or not message_id:
            return False
        try:
            message = await channel.fetch_message(int(message_id))
        except (ValueError, AttributeError, discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False
        try:
            await message.edit(content=self._close_confirm_question_text(), view=view)
            return True
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False

    async def _fetch_message(
        self,
        channel: discord.abc.Messageable | None,
        message_id: str | None,
    ) -> discord.Message | None:
        if channel is None or not message_id:
            return None
        try:
            return await channel.fetch_message(int(message_id))
        except (ValueError, AttributeError, discord.NotFound, discord.Forbidden, discord.HTTPException):
            return None

    async def _set_permissions_if_needed(
        self,
        channel: discord.TextChannel,
        target: discord.Member | None,
        overwrite: discord.PermissionOverwrite,
    ) -> bool:
        if target is None:
            return False
        current = self._current_overwrite(channel, target)
        if current == overwrite:
            return False
        await channel.set_permissions(target, overwrite=overwrite)
        return True

    def _current_view_access(self, channel: discord.TextChannel, target: discord.Member | None) -> bool | None:
        overwrite = self._current_overwrite(channel, target)
        if overwrite is None:
            return None
        return overwrite.view_channel

    def _current_overwrite(
        self,
        channel: discord.TextChannel,
        target: discord.Member | None,
    ) -> discord.PermissionOverwrite | None:
        if target is None:
            return None
        overwrites = getattr(channel, "overwrites", None)
        if isinstance(overwrites, dict):
            for current_target, overwrite in overwrites.items():
                if getattr(current_target, "id", None) == target.id:
                    return overwrite
        return None

    def _close_notice_text(self, creator_id: str) -> str:
        return CLOSE_NOTICE_TEMPLATE.format(creator_id=creator_id)

    async def _edit_channel_if_needed(
        self,
        channel: discord.TextChannel,
        *,
        name: str | None = None,
        topic: str | None = None,
        category: discord.CategoryChannel | None | object = _UNSET,
        overwrites: dict[discord.abc.Snowflake, discord.PermissionOverwrite] | None = None,
        reason: str,
    ) -> bool:
        updates: dict[str, object] = {}
        if name is not None and channel.name != name:
            updates["name"] = name
        if topic is not None and getattr(channel, "topic", None) != topic:
            updates["topic"] = topic
        if category is not _UNSET and getattr(channel, "category", None) != category:
            updates["category"] = category
        if overwrites is not None and getattr(channel, "overwrites", None) != overwrites:
            updates["overwrites"] = overwrites
        if not updates:
            return False
        await channel.edit(reason=reason, **updates)
        return True

    async def _edit_channel_name_if_needed(
        self,
        channel: discord.TextChannel,
        target_name: str,
        *,
        reason: str,
    ) -> bool:
        return await self._edit_channel_if_needed(channel, name=target_name, reason=reason)

    def _open_creator_overwrite(self) -> discord.PermissionOverwrite:
        return discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            attach_files=True,
            embed_links=True,
        )

    def _closed_creator_overwrite(self) -> discord.PermissionOverwrite:
        return discord.PermissionOverwrite(view_channel=False)

    def _staff_overwrite(self) -> discord.PermissionOverwrite:
        return discord.PermissionOverwrite(
            view_channel=True,
            send_messages=True,
            read_message_history=True,
            manage_messages=True,
            attach_files=True,
            embed_links=True,
        )

    def _mention_message(self, ticket: TicketRecord, spec: TicketSpec) -> str:
        ping_mentions = " или ".join(f"<@&{role_id}>" for role_id in get_ping_role_ids(spec.key))
        return spec.mention_message_template.format(
            user=f"<@{ticket.creator_id}>",
            staff=ping_mentions,
        )

    def _ticket_embed(self, spec: TicketSpec) -> discord.Embed:
        embed = discord.Embed(
            title=spec.embed_title,
            description=spec.embed_description,
            color=spec.embed_color,
        )
        embed.set_footer(text=TICKET_EMBED_FOOTER, icon_url=BRAND_IMAGE_URL)
        return embed

    def _answers_embed(self, answers: list[tuple[str, str]]) -> discord.Embed:
        embed = discord.Embed(color=NEUTRAL_BLOCK_COLOR)
        for label, value in answers:
            embed.add_field(name=label, value=self._code_row(value), inline=False)
        return embed

    def _code_row(self, value: str) -> str:
        cleaned = (value or "").strip() or "—"
        cleaned = cleaned.replace("```", "'''")
        if len(cleaned) > 1000:
            cleaned = cleaned[:997] + "..."
        return f"```text\n{cleaned}\n```"

    def _status_embed(self, color: int, title: str) -> discord.Embed:
        return discord.Embed(description=title, color=color)

    def build_action_embed(self, description: str) -> discord.Embed:
        return discord.Embed(description=description, color=ACTION_NOTICE_COLOR)

    def _closed_state_embed(self) -> discord.Embed:
        return discord.Embed(
            description=f"```text\n{CLOSED_STATE_BLOCK_TEXT}\n```",
            color=NEUTRAL_BLOCK_COLOR,
        )

    def build_transcript_summary_embed(self, ticket: TicketRecord, transcript: TranscriptPayload) -> discord.Embed:
        spec = TICKET_SPECS[ticket.type]
        embed = discord.Embed(color=0x2ECC71)
        if transcript.creator_name:
            if transcript.creator_avatar_url:
                embed.set_author(name=transcript.creator_name, icon_url=transcript.creator_avatar_url)
            else:
                embed.set_author(name=transcript.creator_name)
        embed.add_field(name=SUMMARY_FIELD_CREATOR, value=f"<@{ticket.creator_id}>", inline=True)
        embed.add_field(name=SUMMARY_FIELD_TICKET_NAME, value=transcript.channel_name, inline=True)
        embed.add_field(name=SUMMARY_FIELD_CATEGORY, value=spec.category_label, inline=True)
        embed.add_field(
            name=SUMMARY_FIELD_PARTICIPANTS,
            value=self._participants_block(transcript.participants),
            inline=False,
        )
        return embed

    def _participants_block(self, participants: list[TranscriptParticipant]) -> str:
        if not participants:
            return PARTICIPANTS_NOT_FOUND_TEXT
        lines = [f"{person.message_count} - <@{person.user_id}> - {person.user_name}" for person in participants]
        text = "\n".join(lines)
        return text[:1021] + "..." if len(text) > 1024 else text

    def _open_view(self, ticket_id: str):
        from bot.discord_app.views.ticket_actions import OpenTicketView

        return OpenTicketView(ticket_id, self)

    def _closed_view(self, ticket_id: str):
        from bot.discord_app.views.ticket_actions import ClosedTicketView

        return ClosedTicketView(ticket_id, self)

    def _close_confirm_view(self, ticket_id: str):
        from bot.discord_app.views.ticket_actions import CloseConfirmView

        return CloseConfirmView(ticket_id, self)

    def _close_confirm_question_text(self) -> str:
        return CLOSE_CONFIRM_QUESTION_TEXT


__all__ = [
    "TICKET_SPECS",
    "TicketRecord",
    "TicketService",
    "TranscriptParticipant",
    "TranscriptPayload",
    "TranscriptSyncResult",
]
