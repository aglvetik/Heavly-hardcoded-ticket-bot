"""Minimal hardcoded RISE ticket bot runtime."""

from __future__ import annotations

import discord
from discord.ext import commands
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from bot.core.rise_constants import PANEL_CHANNEL_ID, PANEL_FOOTER, SERVER_ID
from bot.discord_app.views.panels import MainPanelView, build_panel_embed
from bot.discord_app.views.ticket_actions import CloseConfirmView, ClosedTicketView, OpenTicketView
from bot.services.ticket_service import TicketService
from bot.services.transcript_service import TranscriptService


class RiseTicketBot(commands.Bot):
    def __init__(
        self,
        *,
        token: str,
        application_id: int | None,
        engine: AsyncEngine,
        session_factory: async_sessionmaker[AsyncSession],
        command_sync_guild_id: int | None = None,
    ) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.members = True
        intents.messages = True
        intents.message_content = True
        super().__init__(
            command_prefix="!",
            intents=intents,
            application_id=application_id,
        )
        self.token = token
        self.engine = engine
        self.session_factory = session_factory
        self.command_sync_guild_id = command_sync_guild_id
        self.ticket_service = TicketService(self, session_factory)
        self.transcript_service = TranscriptService(self)
        self._ready_once = False

    async def setup_hook(self) -> None:
        await self.load_extension("bot.discord_app.cogs.runtime_commands")

    async def on_ready(self) -> None:
        if self._ready_once:
            return
        self._ready_once = True
        await self._restore_views()
        await self._ensure_panel_message()
        await self._sync_commands()

    async def close(self) -> None:
        await self.engine.dispose()
        await super().close()

    async def _restore_views(self) -> None:
        tickets = await self.ticket_service.restore_runtime_tickets()
        for ticket in tickets:
            if ticket.state == "open":
                view = OpenTicketView(ticket.id, self.ticket_service)
                if ticket.action_message_id:
                    self.add_view(view, message_id=int(ticket.action_message_id))
                    self.ticket_service.remember_restored_view(ticket.id, "open", ticket.action_message_id, view)
                else:
                    self.add_view(view)
                if ticket.close_confirm_message_id:
                    confirm_view = CloseConfirmView(ticket.id, self.ticket_service)
                    self.add_view(confirm_view, message_id=int(ticket.close_confirm_message_id))
                    self.ticket_service.remember_restored_view(
                        ticket.id,
                        "confirm",
                        ticket.close_confirm_message_id,
                        confirm_view,
                    )
            else:
                view = ClosedTicketView(ticket.id, self.ticket_service)
                if ticket.closed_message_id:
                    self.add_view(view, message_id=int(ticket.closed_message_id))
                    self.ticket_service.remember_restored_view(ticket.id, "closed", ticket.closed_message_id, view)
                else:
                    self.add_view(view)

    async def _ensure_panel_message(self) -> None:
        guild = self.get_guild(int(SERVER_ID))
        if guild is None:
            return

        await self.ticket_service.ensure_schema_defaults(str(guild.id))
        channel = guild.get_channel(int(PANEL_CHANNEL_ID))
        if not isinstance(channel, discord.TextChannel):
            return

        view = MainPanelView(self.ticket_service)
        self.add_view(view)
        async for message in channel.history(limit=25):
            if message.author.id != self.user.id:
                continue
            if not message.embeds:
                continue
            footer = message.embeds[0].footer
            if footer and footer.text == PANEL_FOOTER:
                await message.edit(embed=build_panel_embed(), view=view)
                return

        await channel.send(embed=build_panel_embed(), view=view)

    async def _sync_commands(self) -> None:
        if self.command_sync_guild_id:
            guild = discord.Object(id=self.command_sync_guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            return
        await self.tree.sync()
