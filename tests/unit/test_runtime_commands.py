from __future__ import annotations

from types import SimpleNamespace

from bot.core.rise_constants import CHANGEGROUP_TARGET_ORDER, CHANGEGROUP_TARGETS
from bot.discord_app.cogs.runtime_commands import CHANGEGROUP_CHOICES, RuntimeCommands


def test_runtime_command_surface_matches_hardcoded_set():
    cog = RuntimeCommands(SimpleNamespace())

    names = {command.name for command in cog.get_app_commands()}

    assert names == {"close", "delete", "add", "remove", "transcript", "rename", "changegroup"}
    assert "claim" not in names


def test_changegroup_choices_match_hardcoded_targets():
    assert [choice.value for choice in CHANGEGROUP_CHOICES] == list(CHANGEGROUP_TARGET_ORDER)
    assert [choice.name for choice in CHANGEGROUP_CHOICES] == [
        CHANGEGROUP_TARGETS[key][1] for key in CHANGEGROUP_TARGET_ORDER
    ]
    assert [choice.name for choice in CHANGEGROUP_CHOICES] == [
        "Жалоба на игрока",
        "Апелляция / Жалоба на админа",
        "Стать админом",
        "Другие вопросы",
        "VIP-Статус",
    ]
