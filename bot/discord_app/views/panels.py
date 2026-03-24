"""Fixed panel and modals for the hardcoded RISE bot."""

from __future__ import annotations

from typing import Any

import discord

from bot.core.rise_constants import (
    BRAND_IMAGE_URL,
    GENERIC_ACTION_ERROR_TEXT,
    MAIN_PANEL_BUTTON_ORDER,
    PANEL_ACCENT_COLOR,
    PANEL_DESCRIPTION,
    PANEL_FOOTER,
    SERVER_ONLY_COMMAND_TEXT,
    STEAM_ID_VALIDATION_TEXT,
    TICKET_CREATED_TEMPLATE,
    TICKET_SPECS,
    TicketSpec,
)
from bot.discord_app.interaction_utils import safe_send_message, safe_send_modal
from bot.services.ticket_service import TicketService


def build_panel_embed() -> discord.Embed:
    embed = discord.Embed(
        description=PANEL_DESCRIPTION,
        color=PANEL_ACCENT_COLOR,
    )
    embed.set_thumbnail(url=BRAND_IMAGE_URL)
    embed.set_footer(text=PANEL_FOOTER, icon_url=BRAND_IMAGE_URL)
    return embed


def _error_text(exc: Exception) -> str:
    text = str(exc).strip()
    return text or GENERIC_ACTION_ERROR_TEXT


def _build_modal_input(
    label: str,
    placeholder: str,
    required: bool,
    style: discord.TextStyle,
    max_length: int,
) -> discord.ui.Label[Any]:
    return discord.ui.Label(
        text=label,
        component=discord.ui.TextInput(
            placeholder=placeholder or None,
            required=required,
            style=style,
            max_length=max_length,
        ),
    )


def _validate_answers(answers: list[tuple[str, str]]) -> None:
    for label, value in answers:
        if "SteamID64" not in label:
            continue
        digits = value.strip()
        if not digits.isdigit() or len(digits) != 17:
            raise ValueError(STEAM_ID_VALIDATION_TEXT)


class TicketModal(discord.ui.Modal):
    def __init__(self, ticket_type: str, ticket_service: TicketService) -> None:
        spec = TICKET_SPECS[ticket_type]
        super().__init__(title=spec.modal_title)
        self.ticket_type = ticket_type
        self.ticket_service = ticket_service
        self._inputs = [
            _build_modal_input(label, placeholder, required, style, max_length)
            for label, placeholder, required, style, max_length in spec.fields
        ]
        for item in self._inputs:
            self.add_item(item)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await safe_send_message(interaction, content=SERVER_ONLY_COMMAND_TEXT, ephemeral=True)
            return

        try:
            answers = [(item.text, str(item.component.value or "").strip()) for item in self._inputs]
            _validate_answers(answers)
            ticket = await self.ticket_service.create_ticket(
                str(interaction.guild_id),
                interaction.user,
                self.ticket_type,
                answers,
            )
            await safe_send_message(
                interaction,
                content=TICKET_CREATED_TEMPLATE.format(channel_id=ticket.channel_id),
                ephemeral=True,
            )
        except Exception as exc:
            await safe_send_message(interaction, content=_error_text(exc), ephemeral=True)


class PanelButton(discord.ui.Button["MainPanelView"]):
    def __init__(self, spec: TicketSpec) -> None:
        super().__init__(
            label=spec.button_label,
            emoji=spec.button_emoji,
            style=spec.button_style,
            row=spec.row,
            disabled=False,
            custom_id=f"rise:panel:{spec.key}",
        )
        self.ticket_type = spec.key

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        await safe_send_modal(interaction, TicketModal(self.ticket_type, self.view.ticket_service))


class MainPanelView(discord.ui.View):
    def __init__(self, ticket_service: TicketService) -> None:
        super().__init__(timeout=None)
        self.ticket_service = ticket_service
        for key in MAIN_PANEL_BUTTON_ORDER:
            self.add_item(PanelButton(TICKET_SPECS[key]))
