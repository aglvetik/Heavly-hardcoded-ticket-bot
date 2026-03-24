"""Small helpers for Discord interaction race conditions."""

from __future__ import annotations

import logging

import discord

from bot.core.rise_constants import KNOWN_INTERACTION_ERROR_CODES


logger = logging.getLogger("rise-ticket-bot.interactions")


def _is_known_interaction_error(exc: Exception) -> bool:
    if isinstance(exc, discord.NotFound):
        return True
    return isinstance(exc, discord.HTTPException) and exc.code in KNOWN_INTERACTION_ERROR_CODES


def _log_known_interaction_error(exc: Exception) -> None:
    logger.debug("Ignoring Discord interaction race condition: %s", exc)


async def safe_send_message(interaction: discord.Interaction, **kwargs) -> bool:
    try:
        if interaction.response.is_done():
            await interaction.followup.send(**kwargs)
        else:
            await interaction.response.send_message(**kwargs)
        return True
    except Exception as exc:
        if _is_known_interaction_error(exc):
            _log_known_interaction_error(exc)
            return False
        raise


async def safe_send_modal(interaction: discord.Interaction, modal: discord.ui.Modal) -> bool:
    try:
        if interaction.response.is_done():
            return False
        await interaction.response.send_modal(modal)
        return True
    except Exception as exc:
        if _is_known_interaction_error(exc):
            _log_known_interaction_error(exc)
            return False
        raise


async def safe_defer(interaction: discord.Interaction, *, ephemeral: bool = False) -> bool:
    try:
        if interaction.response.is_done():
            return True
        await interaction.response.defer(ephemeral=ephemeral)
        return True
    except Exception as exc:
        if _is_known_interaction_error(exc):
            _log_known_interaction_error(exc)
            return False
        raise


async def safe_delete_message(message: discord.Message | None) -> bool:
    if message is None:
        return False
    try:
        await message.delete()
        return True
    except Exception as exc:
        if _is_known_interaction_error(exc):
            _log_known_interaction_error(exc)
            return False
        raise


async def safe_channel_send(channel, **kwargs) -> bool:
    try:
        await channel.send(**kwargs)
        return True
    except Exception as exc:
        if _is_known_interaction_error(exc):
            _log_known_interaction_error(exc)
            return False
        raise
