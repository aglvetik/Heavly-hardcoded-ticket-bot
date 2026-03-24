"""Ticket action buttons for the hardcoded RISE bot."""

from __future__ import annotations

import logging

import discord

from bot.core.rise_constants import (
    CLOSE_CANCEL_BUTTON_LABEL,
    CLOSE_CANCELLED_CONFIRMATION_TEXT,
    CLOSE_CONFIRM_BUTTON_LABEL,
    CLOSE_CONFIRM_OPEN_FAILED_TEXT,
    CLOSE_CONFIRM_QUESTION_TEXT,
    DELETE_BUTTON_EMOJI,
    DELETE_BUTTON_LABEL,
    GENERIC_ACTION_ERROR_TEXT,
    OPEN_CLOSE_BUTTON_EMOJI,
    OPEN_CLOSE_BUTTON_LABEL,
    REOPEN_BUTTON_EMOJI,
    REOPEN_BUTTON_LABEL,
    TICKET_DELETED_CONFIRMATION_TEXT,
    TICKET_REOPENED_CONFIRMATION_TEXT,
)
from bot.discord_app.interaction_utils import safe_defer, safe_delete_message, safe_send_message
from bot.services.ticket_service import TicketService

logger = logging.getLogger(__name__)


def _error_text(exc: Exception) -> str:
    text = str(exc).strip()
    return text or GENERIC_ACTION_ERROR_TEXT


class CloseConfirmYes(discord.ui.Button["CloseConfirmView"]):
    def __init__(self, ticket_id: str) -> None:
        super().__init__(
            label=CLOSE_CONFIRM_BUTTON_LABEL,
            style=discord.ButtonStyle.danger,
            custom_id=f"rise:close:yes:{ticket_id}",
        )
        self.ticket_id = ticket_id

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        try:
            await safe_defer(interaction)
            await self.view.ticket_service.confirm_close_ticket(
                self.ticket_id,
                interaction.user,
                message_id=str(interaction.message.id) if interaction.message is not None else None,
            )
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)


class CloseConfirmNo(discord.ui.Button["CloseConfirmView"]):
    def __init__(self, ticket_id: str) -> None:
        super().__init__(
            label=CLOSE_CANCEL_BUTTON_LABEL,
            style=discord.ButtonStyle.secondary,
            custom_id=f"rise:close:no:{ticket_id}",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if interaction.message is not None:
            await safe_defer(interaction)
            await self.view.ticket_service.cancel_close_confirmation(
                self.view.ticket_id,
                message_id=str(interaction.message.id),
            )
            return
        await safe_send_message(interaction, content=CLOSE_CANCELLED_CONFIRMATION_TEXT, ephemeral=True)


class CloseConfirmView(discord.ui.View):
    def __init__(self, ticket_id: str, ticket_service: TicketService) -> None:
        super().__init__(timeout=None)
        self.ticket_id = ticket_id
        self.ticket_service = ticket_service
        self.add_item(CloseConfirmYes(ticket_id))
        self.add_item(CloseConfirmNo(ticket_id))


class CloseButton(discord.ui.Button["OpenTicketView"]):
    def __init__(self, ticket_id: str) -> None:
        super().__init__(
            label=OPEN_CLOSE_BUTTON_LABEL,
            emoji=OPEN_CLOSE_BUTTON_EMOJI,
            style=discord.ButtonStyle.secondary,
            custom_id=f"rise:close:{ticket_id}",
        )
        self.ticket_id = ticket_id

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        try:
            await safe_defer(interaction)
            await self.view.ticket_service.show_close_confirmation(self.ticket_id)
        except Exception:
            logger.exception("Failed to open close confirmation for ticket %s", self.ticket_id)
            await safe_send_message(
                interaction,
                content=CLOSE_CONFIRM_OPEN_FAILED_TEXT,
                ephemeral=True,
            )


class ReopenButton(discord.ui.Button["ClosedTicketView"]):
    def __init__(self, ticket_id: str) -> None:
        super().__init__(
            label=REOPEN_BUTTON_LABEL,
            emoji=REOPEN_BUTTON_EMOJI,
            style=discord.ButtonStyle.secondary,
            custom_id=f"rise:reopen:{ticket_id}",
        )
        self.ticket_id = ticket_id

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        try:
            await safe_defer(interaction, ephemeral=True)
            await self.view.ticket_service.reopen_ticket(self.ticket_id)
            await safe_send_message(interaction, content=TICKET_REOPENED_CONFIRMATION_TEXT, ephemeral=True)
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)


class DeleteButton(discord.ui.Button["ClosedTicketView"]):
    def __init__(self, ticket_id: str) -> None:
        super().__init__(
            label=DELETE_BUTTON_LABEL,
            emoji=DELETE_BUTTON_EMOJI,
            style=discord.ButtonStyle.danger,
            custom_id=f"rise:delete:{ticket_id}",
        )
        self.ticket_id = ticket_id

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        try:
            await safe_defer(interaction, ephemeral=True)
            await self.view.ticket_service.delete_ticket(self.ticket_id)
            await safe_send_message(interaction, content=TICKET_DELETED_CONFIRMATION_TEXT, ephemeral=True)
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)


class OpenTicketView(discord.ui.View):
    def __init__(self, ticket_id: str, ticket_service: TicketService) -> None:
        super().__init__(timeout=None)
        self.ticket_service = ticket_service
        self.add_item(CloseButton(ticket_id))


class ClosedTicketView(discord.ui.View):
    def __init__(self, ticket_id: str, ticket_service: TicketService) -> None:
        super().__init__(timeout=None)
        self.ticket_service = ticket_service
        self.add_item(ReopenButton(ticket_id))
        self.add_item(DeleteButton(ticket_id))
