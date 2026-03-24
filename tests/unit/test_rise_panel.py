from __future__ import annotations

from types import SimpleNamespace

import discord
from discord.ext import commands

from bot.core.rise_constants import (
    BRAND_IMAGE_URL,
    PANEL_ACCENT_COLOR,
    PANEL_CHANNEL_ID,
    PANEL_DESCRIPTION,
    PANEL_FOOTER,
    RULES_CHANNEL_ID,
)
from bot.discord_app.views.panels import MainPanelView, build_panel_embed


def test_main_panel_rows_and_active_buttons():
    view = MainPanelView(SimpleNamespace())
    buttons = [item for item in view.children if getattr(item, "custom_id", None)]

    assert len(buttons) == 6
    assert view.timeout is None
    assert view.is_persistent() is True
    assert sum(1 for item in buttons if item.row == 0) == 2
    assert sum(1 for item in buttons if item.row == 1) == 2
    assert sum(1 for item in buttons if item.row == 2) == 2
    assert all(item.disabled is False for item in buttons)

    assert [item.custom_id for item in buttons] == [
        "rise:panel:report",
        "rise:panel:vip",
        "rise:panel:question",
        "rise:panel:admin_complaint",
        "rise:panel:event",
        "rise:panel:hr",
    ]
    assert str(buttons[0].emoji) == "⛔"
    assert str(buttons[1].emoji) == "⭐"
    assert str(buttons[2].emoji) == "❓"
    assert str(buttons[3].emoji) == "📄"
    assert str(buttons[4].emoji) == "🎥"
    assert str(buttons[5].emoji) == "💼"


def test_panel_embed_matches_hardcoded_rise_copy():
    embed = build_panel_embed()

    assert embed.title is None
    assert embed.color.value == PANEL_ACCENT_COLOR
    assert "support@rise-s.ru" in (embed.description or "")
    assert f"<#{RULES_CHANNEL_ID}>" in (embed.description or "")
    assert PANEL_DESCRIPTION.splitlines()[0] in (embed.description or "")
    assert PANEL_DESCRIPTION.splitlines()[-1] in (embed.description or "")
    assert embed.thumbnail.url == BRAND_IMAGE_URL
    assert embed.image.url is None
    assert embed.footer.text == PANEL_FOOTER
    assert embed.footer.icon_url == BRAND_IMAGE_URL


def test_panel_posts_to_fixed_channel():
    assert PANEL_CHANNEL_ID.isdigit()


def test_main_panel_can_be_registered_as_persistent_view():
    bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
    bot.add_view(MainPanelView(SimpleNamespace()))
