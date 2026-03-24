"""Minimal Russian slash commands for live ticket operations."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.core.rise_constants import (
    ACTION_ADD_MEMBER_TEMPLATE,
    ACTION_CHANGEGROUP_TEMPLATE,
    ACTION_REMOVE_MEMBER_TEMPLATE,
    ACTION_RENAME_TEMPLATE,
    ACTION_TRANSCRIPT_TEMPLATE,
    CHANNEL_RENAMED_CONFIRMATION_TEMPLATE,
    CHANGEGROUP_CHOICES as CHANGEGROUP_VISIBLE_CHOICES,
    CHANGEGROUP_TARGETS,
    COMMAND_DESCRIPTION_ADD,
    COMMAND_DESCRIPTION_CHANGEGROUP,
    COMMAND_DESCRIPTION_CLOSE,
    COMMAND_DESCRIPTION_DELETE,
    COMMAND_DESCRIPTION_REMOVE,
    COMMAND_DESCRIPTION_RENAME,
    COMMAND_DESCRIPTION_TRANSCRIPT,
    COMMAND_PARAM_CHANNEL,
    COMMAND_PARAM_CHANNEL_DESCRIPTION,
    COMMAND_PARAM_GROUP,
    COMMAND_PARAM_GROUP_DESCRIPTION,
    COMMAND_PARAM_MEMBER,
    COMMAND_PARAM_NAME,
    GENERIC_ACTION_ERROR_TEXT,
    GROUP_UPDATED_CONFIRMATION_TEXT,
    MEMBER_ADDED_CONFIRMATION_TEMPLATE,
    MEMBER_REMOVED_CONFIRMATION_TEMPLATE,
    SERVER_ONLY_COMMAND_TEXT,
    STAFF_ONLY_COMMAND_TEXT,
    STAFF_ROLE_IDS,
    TICKET_CHANNEL_ONLY_TEXT,
    TICKET_CLOSED_CONFIRMATION_TEXT,
    TICKET_DELETED_CONFIRMATION_TEXT,
    TRANSCRIPT_EXPORTED_CONFIRMATION_TEMPLATE,
)
from bot.discord_app.interaction_utils import safe_channel_send, safe_defer, safe_send_message


CHANGEGROUP_CHOICES = [
    app_commands.Choice(name=label, value=value) for label, value in CHANGEGROUP_VISIBLE_CHOICES
]


def _error_text(exc: Exception) -> str:
    text = str(exc).strip()
    return text or GENERIC_ACTION_ERROR_TEXT


def _check_staff(member: discord.Member) -> None:
    if member.guild_permissions.manage_guild:
        return
    if STAFF_ROLE_IDS.isdisjoint({str(role.id) for role in member.roles}):
        raise ValueError(STAFF_ONLY_COMMAND_TEXT)


def _require_member(interaction: discord.Interaction) -> discord.Member:
    if not isinstance(interaction.user, discord.Member):
        raise ValueError(SERVER_ONLY_COMMAND_TEXT)
    return interaction.user


async def _ticket_from_channel(bot, guild_id: int | None, channel_id: int | None):
    if guild_id is None or channel_id is None:
        raise ValueError(TICKET_CHANNEL_ONLY_TEXT)
    return await bot.ticket_service.find_ticket_by_channel(str(guild_id), str(channel_id))


async def _current_ticket(bot, interaction: discord.Interaction):
    return await _ticket_from_channel(bot, interaction.guild_id, interaction.channel_id)


async def _send_action_notice(bot, channel: discord.TextChannel | None, description: str) -> None:
    if not isinstance(channel, discord.TextChannel):
        return
    await safe_channel_send(channel, embed=bot.ticket_service.build_action_embed(description))


class RuntimeCommands(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot

    @app_commands.command(name="close", description=COMMAND_DESCRIPTION_CLOSE)
    async def close(self, interaction: discord.Interaction) -> None:
        try:
            member = _require_member(interaction)
            _check_staff(member)
            await safe_defer(interaction, ephemeral=True)
            ticket = await _current_ticket(self.bot, interaction)
            await self.bot.ticket_service.close_ticket(ticket.id, member)
            await safe_send_message(interaction, content=TICKET_CLOSED_CONFIRMATION_TEXT, ephemeral=True)
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)

    @app_commands.command(name="delete", description=COMMAND_DESCRIPTION_DELETE)
    async def delete(self, interaction: discord.Interaction) -> None:
        try:
            member = _require_member(interaction)
            _check_staff(member)
            await safe_defer(interaction, ephemeral=True)
            ticket = await _current_ticket(self.bot, interaction)
            await self.bot.ticket_service.delete_ticket(ticket.id)
            await safe_send_message(interaction, content=TICKET_DELETED_CONFIRMATION_TEXT, ephemeral=True)
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)

    @app_commands.command(name="add", description=COMMAND_DESCRIPTION_ADD)
    @app_commands.rename(member=COMMAND_PARAM_MEMBER)
    async def add(self, interaction: discord.Interaction, member: discord.Member) -> None:
        try:
            moderator = _require_member(interaction)
            _check_staff(moderator)
            await safe_defer(interaction, ephemeral=True)
            ticket = await _current_ticket(self.bot, interaction)
            channel = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None
            await self.bot.ticket_service.add_member(ticket.id, member)
            await _send_action_notice(
                self.bot,
                channel,
                ACTION_ADD_MEMBER_TEMPLATE.format(moderator=moderator.mention, member=member.mention),
            )
            await safe_send_message(
                interaction,
                content=MEMBER_ADDED_CONFIRMATION_TEMPLATE.format(member=member.mention),
                ephemeral=True,
            )
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)

    @app_commands.command(name="remove", description=COMMAND_DESCRIPTION_REMOVE)
    @app_commands.rename(member=COMMAND_PARAM_MEMBER)
    async def remove(self, interaction: discord.Interaction, member: discord.Member) -> None:
        try:
            moderator = _require_member(interaction)
            _check_staff(moderator)
            await safe_defer(interaction, ephemeral=True)
            ticket = await _current_ticket(self.bot, interaction)
            channel = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None
            await self.bot.ticket_service.remove_member(ticket.id, member)
            await _send_action_notice(
                self.bot,
                channel,
                ACTION_REMOVE_MEMBER_TEMPLATE.format(moderator=moderator.mention, member=member.mention),
            )
            await safe_send_message(
                interaction,
                content=MEMBER_REMOVED_CONFIRMATION_TEMPLATE.format(member=member.mention),
                ephemeral=True,
            )
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)

    @app_commands.command(name="transcript", description=COMMAND_DESCRIPTION_TRANSCRIPT)
    async def transcript(self, interaction: discord.Interaction) -> None:
        try:
            moderator = _require_member(interaction)
            _check_staff(moderator)
            await safe_defer(interaction, ephemeral=True)
            ticket = await _current_ticket(self.bot, interaction)
            channel = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None
            result = await self.bot.transcript_service.export(ticket)
            await _send_action_notice(
                self.bot,
                channel,
                ACTION_TRANSCRIPT_TEMPLATE.format(moderator=moderator.mention),
            )
            await safe_send_message(
                interaction,
                content=TRANSCRIPT_EXPORTED_CONFIRMATION_TEMPLATE.format(
                    channel_id=result.payload.destination_channel_id
                ),
                ephemeral=True,
            )
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)

    @app_commands.command(name="rename", description=COMMAND_DESCRIPTION_RENAME)
    @app_commands.rename(name=COMMAND_PARAM_NAME)
    async def rename(self, interaction: discord.Interaction, name: str) -> None:
        try:
            moderator = _require_member(interaction)
            _check_staff(moderator)
            await safe_defer(interaction, ephemeral=True)
            ticket = await _current_ticket(self.bot, interaction)
            channel = interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None
            await self.bot.ticket_service.rename_ticket(ticket.id, name)
            await _send_action_notice(
                self.bot,
                channel,
                ACTION_RENAME_TEMPLATE.format(moderator=moderator.mention),
            )
            await safe_send_message(
                interaction,
                content=CHANNEL_RENAMED_CONFIRMATION_TEMPLATE.format(name=name),
                ephemeral=True,
            )
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)

    @app_commands.command(name="changegroup", description=COMMAND_DESCRIPTION_CHANGEGROUP)
    @app_commands.rename(channel=COMMAND_PARAM_CHANNEL, group=COMMAND_PARAM_GROUP)
    @app_commands.describe(channel=COMMAND_PARAM_CHANNEL_DESCRIPTION, group=COMMAND_PARAM_GROUP_DESCRIPTION)
    @app_commands.choices(group=CHANGEGROUP_CHOICES)
    async def changegroup(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
        group: str,
    ) -> None:
        try:
            moderator = _require_member(interaction)
            _check_staff(moderator)
            await safe_defer(interaction, ephemeral=True)
            ticket = await _ticket_from_channel(self.bot, interaction.guild_id, channel.id)
            target_type, target_label = CHANGEGROUP_TARGETS[group]
            await self.bot.ticket_service.change_ticket_group(ticket.id, target_type)
            await _send_action_notice(
                self.bot,
                channel,
                ACTION_CHANGEGROUP_TEMPLATE.format(moderator=moderator.mention, category=target_label),
            )
            await safe_send_message(interaction, content=GROUP_UPDATED_CONFIRMATION_TEXT, ephemeral=True)
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(RuntimeCommands(bot))
