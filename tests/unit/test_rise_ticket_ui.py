from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace

import discord

from bot.core.rise_constants import (
    ADMIN_ROLE_ID,
    APPEAL_ROLE_ID,
    APPEAL_TRANSCRIPT_CHANNEL_ID,
    BRAND_IMAGE_URL,
    EVENT_ROLE_ID,
    EVENT_TRANSCRIPT_CHANNEL_ID,
    GLOBAL_ALL_TICKETS_ROLE_IDS,
    HR_ROLE_ID,
    HR_TRANSCRIPT_CHANNEL_ID,
    MOD_ROLE_ID,
    REPORT_QUESTION_ACCESS_ROLE_ID_1,
    REPORT_QUESTION_ACCESS_ROLE_ID_2,
    REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID,
    TICKET_COUNTER_START,
    TICKET_TYPE_ROLE_RULES,
    TICKET_SPECS,
    VIP_TRANSCRIPT_CHANNEL_ID,
    VIP_ROLE_ID,
    get_all_effective_access_role_ids,
    get_ping_role_ids,
    get_work_role_ids,
)
from bot.discord_app.views.ticket_actions import CloseButton, CloseConfirmView, DeleteButton, ReopenButton
from bot.services.ticket_service import TicketRecord, TicketService, TranscriptParticipant, TranscriptPayload
from bot.services.transcript_service import TranscriptService


def _service() -> TicketService:
    user = SimpleNamespace(display_avatar=SimpleNamespace(url="https://example.com/avatar.png"))
    bot = SimpleNamespace(get_user=lambda user_id: user, get_guild=lambda guild_id: None)
    return TicketService(bot, None)


@dataclass(frozen=True)
class _FakePrincipal:
    id: int


class _FakeGuild:
    def __init__(self) -> None:
        self.default_role = _FakePrincipal(1)
        self.me = _FakePrincipal(999)
        self._roles = {
            int(ADMIN_ROLE_ID): _FakePrincipal(int(ADMIN_ROLE_ID)),
            int(HR_ROLE_ID): _FakePrincipal(int(HR_ROLE_ID)),
            int(VIP_ROLE_ID): _FakePrincipal(int(VIP_ROLE_ID)),
            int(APPEAL_ROLE_ID): _FakePrincipal(int(APPEAL_ROLE_ID)),
            int(EVENT_ROLE_ID): _FakePrincipal(int(EVENT_ROLE_ID)),
            int(MOD_ROLE_ID): _FakePrincipal(int(MOD_ROLE_ID)),
            int(REPORT_QUESTION_ACCESS_ROLE_ID_1): _FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)),
            int(REPORT_QUESTION_ACCESS_ROLE_ID_2): _FakePrincipal(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)),
        }

    def get_role(self, role_id: int):
        return self._roles.get(role_id)


def test_ticket_messages_match_requested_wording():
    service = _service()
    ticket = TicketRecord(
        id="1",
        guild_id="10",
        number=5000,
        type="report",
        creator_id="42",
        channel_id="100",
        state="open",
        created_at=datetime(2026, 3, 22, 12, 0, 0),
    )

    report_ping_mentions = " или ".join(f"<@&{role_id}>" for role_id in get_ping_role_ids("report"))
    admin_complaint_mentions = " или ".join(
        f"<@&{role_id}>" for role_id in get_ping_role_ids("admin_complaint")
    )

    assert service._mention_message(ticket, TICKET_SPECS["report"]) == (
        "<@42>, спасибо за обращение!\n"
        f"{report_ping_mentions}, ответит вам в ближайшее время."
    )
    assert service._mention_message(ticket, TICKET_SPECS["hr"]) == (
        "<@42>, спасибо за обращение!\n"
        f"Наш <@&{HR_ROLE_ID}>, ответит вам в ближайшее время."
    )
    assert service._mention_message(ticket, TICKET_SPECS["vip"]) == (
        "<@42>, спасибо за обращение!\n"
        f"<@&{VIP_ROLE_ID}>, ответит вам в ближайшее время."
    )
    assert service._mention_message(ticket, TICKET_SPECS["admin_complaint"]) == (
        "<@42>, спасибо за обращение!\n"
        f"{admin_complaint_mentions} ответит вам в ближайшее время."
    )
    assert service._mention_message(ticket, TICKET_SPECS["event"]) == (
        "<@42>, спасибо за обращение!\n"
        f"<@&{EVENT_ROLE_ID}> ответит вам в ближайшее время."
    )


def test_ticket_embeds_and_answers_match_requested_structure():
    service = _service()

    info_embed = service._ticket_embed(TICKET_SPECS["question"])
    admin_embed = service._ticket_embed(TICKET_SPECS["admin_complaint"])
    answers_embed = service._answers_embed(
        [("Ваш никнейм:", "PlayerOne"), ("Опишите суть вопроса:", "Нужна помощь")],
    )

    assert info_embed.title == "Прочие вопросы"
    assert info_embed.description == (
        "Пожалуйста сообщите нам о любых уточнениях, если они имеются.\n"
        "Когда ваш вопрос будет решен, нажмите на 🔒, чтобы закрыть тикет."
    )
    assert info_embed.footer.text == "Поддержка игровых серверов RISE"
    assert info_embed.footer.icon_url == BRAND_IMAGE_URL
    assert info_embed.color.value == 0x4C956C

    assert admin_embed.title is None
    assert admin_embed.description.startswith("### Жалоба на админа")
    assert admin_embed.footer.text == "Поддержка игровых серверов RISE"
    assert admin_embed.footer.icon_url == BRAND_IMAGE_URL

    assert answers_embed.title is None
    assert answers_embed.description is None
    assert answers_embed.footer.text is None
    assert answers_embed.fields[0].name == "Ваш никнейм:"
    assert answers_embed.fields[0].value == "```text\nPlayerOne\n```"
    assert answers_embed.fields[1].name == "Опишите суть вопроса:"
    assert answers_embed.fields[1].value == "```text\nНужна помощь\n```"


def test_channel_name_formatting_for_all_types():
    service = _service()

    assert service._format_channel_name(TICKET_SPECS["report"], TICKET_COUNTER_START["report"]) == "report-тикет-5000"
    assert service._format_channel_name(TICKET_SPECS["question"], TICKET_COUNTER_START["question"]) == "тикет-1950"
    assert service._format_channel_name(TICKET_SPECS["hr"], TICKET_COUNTER_START["hr"]) == "hr-тикет-650"
    assert service._format_channel_name(TICKET_SPECS["vip"], TICKET_COUNTER_START["vip"]) == "vip-ticket-1250"
    assert service._format_channel_name(TICKET_SPECS["admin_complaint"], TICKET_COUNTER_START["admin_complaint"]) == "админ-жалоба-700"
    assert service._format_channel_name(TICKET_SPECS["event"], TICKET_COUNTER_START["event"]) == "заявка-0040"


def test_close_ui_matches_requested_labels_and_styles():
    close_button = CloseButton("ticket-1")
    confirm_view = CloseConfirmView("ticket-1", SimpleNamespace(close_ticket=None))
    reopen_button = ReopenButton("ticket-1")
    delete_button = DeleteButton("ticket-1")

    assert close_button.label == "Закрыть"
    assert close_button.emoji.name == "🔒"
    assert close_button.style == discord.ButtonStyle.secondary
    assert [item.label for item in confirm_view.children] == ["Закрыть", "Отменить"]
    assert confirm_view.children[0].style == discord.ButtonStyle.danger
    assert confirm_view.children[1].style == discord.ButtonStyle.secondary
    assert reopen_button.label == "Переоткрыть тикет"
    assert reopen_button.style == discord.ButtonStyle.secondary
    assert delete_button.label == "Убрать тикет"
    assert delete_button.emoji.name == "⛔"


def test_closed_state_embed_matches_requested_compact_copy():
    service = _service()

    embed = service._closed_state_embed()

    assert embed.title is None
    assert embed.footer.text is None
    assert embed.description == (
        '```text\nИгрок более не видит данное сообщение и сам тикет.\n'
        'Скройте тикет нажав на кнопку "Убрать тикет".\n```'
    )


def test_transcript_routing_and_role_rules_match_hardcoded_rules():
    assert TICKET_SPECS["report"].counter_start == TICKET_COUNTER_START["report"]
    assert TICKET_SPECS["question"].counter_start == TICKET_COUNTER_START["question"]
    assert TICKET_SPECS["vip"].counter_start == TICKET_COUNTER_START["vip"]
    assert TICKET_SPECS["hr"].counter_start == TICKET_COUNTER_START["hr"]
    assert TICKET_SPECS["admin_complaint"].counter_start == TICKET_COUNTER_START["admin_complaint"]
    assert TICKET_SPECS["event"].counter_start == TICKET_COUNTER_START["event"]

    assert TICKET_SPECS["report"].transcript_channel_id == REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID
    assert TICKET_SPECS["question"].transcript_channel_id == REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID
    assert TICKET_SPECS["vip"].transcript_channel_id == VIP_TRANSCRIPT_CHANNEL_ID
    assert TICKET_SPECS["hr"].transcript_channel_id == HR_TRANSCRIPT_CHANNEL_ID
    assert TICKET_SPECS["admin_complaint"].transcript_channel_id == APPEAL_TRANSCRIPT_CHANNEL_ID
    assert TICKET_SPECS["event"].transcript_channel_id == EVENT_TRANSCRIPT_CHANNEL_ID

    assert GLOBAL_ALL_TICKETS_ROLE_IDS == [ADMIN_ROLE_ID]
    assert TICKET_TYPE_ROLE_RULES["report"]["ping_role_ids"] == [MOD_ROLE_ID, ADMIN_ROLE_ID]
    assert TICKET_TYPE_ROLE_RULES["question"]["ping_role_ids"] == [MOD_ROLE_ID, ADMIN_ROLE_ID]
    assert TICKET_TYPE_ROLE_RULES["vip"]["ping_role_ids"] == [VIP_ROLE_ID]
    assert TICKET_TYPE_ROLE_RULES["hr"]["ping_role_ids"] == [HR_ROLE_ID]
    assert TICKET_TYPE_ROLE_RULES["admin_complaint"]["ping_role_ids"] == [ADMIN_ROLE_ID, APPEAL_ROLE_ID]
    assert TICKET_TYPE_ROLE_RULES["event"]["ping_role_ids"] == [EVENT_ROLE_ID]

    assert get_work_role_ids("report") == [
        MOD_ROLE_ID,
        REPORT_QUESTION_ACCESS_ROLE_ID_1,
    ]
    assert get_work_role_ids("question") == [
        MOD_ROLE_ID,
        REPORT_QUESTION_ACCESS_ROLE_ID_1,
    ]
    assert get_work_role_ids("vip") == [VIP_ROLE_ID]
    assert get_work_role_ids("hr") == [HR_ROLE_ID]
    assert get_work_role_ids("admin_complaint") == [APPEAL_ROLE_ID]
    assert get_work_role_ids("event") == [EVENT_ROLE_ID]

    assert get_all_effective_access_role_ids("report") == [
        ADMIN_ROLE_ID,
        MOD_ROLE_ID,
        REPORT_QUESTION_ACCESS_ROLE_ID_1,
    ]
    assert get_all_effective_access_role_ids("vip") == [ADMIN_ROLE_ID, VIP_ROLE_ID]
    assert get_all_effective_access_role_ids("hr") == [ADMIN_ROLE_ID, HR_ROLE_ID]
    assert get_all_effective_access_role_ids("event") == [ADMIN_ROLE_ID, EVENT_ROLE_ID]


def test_transcript_summary_embed_matches_requested_compact_shape():
    service = _service()
    ticket = TicketRecord(
        id="1",
        guild_id="10",
        number=650,
        type="hr",
        creator_id="42",
        channel_id="100",
        state="closed",
        created_at=datetime(2026, 3, 22, 12, 0, 0),
    )
    payload = TranscriptPayload(
        filename="rise-hr-650.html",
        destination_channel_id=HR_TRANSCRIPT_CHANNEL_ID,
        participants=[
            TranscriptParticipant(user_id="42", user_name="aglvet#0", avatar_url=None, message_count=6),
            TranscriptParticipant(user_id="99", user_name="Ticket Tool#6207", avatar_url=None, message_count=3),
            TranscriptParticipant(user_id="77", user_name="beerpanda1#0", avatar_url=None, message_count=1),
        ],
        total_messages=10,
        channel_name="hr-тикет-650",
        category_name=None,
        creator_name="aglvet#0",
        creator_avatar_url="https://example.com/avatar.png",
    )

    embed = service.build_transcript_summary_embed(ticket, payload)

    assert embed.title is None
    assert embed.author.name == "aglvet#0"
    assert embed.author.icon_url == "https://example.com/avatar.png"
    assert embed.fields[0].name == "Создатель тикета"
    assert embed.fields[1].value == "hr-тикет-650"
    assert embed.fields[2].value == "Стать админом"
    assert embed.fields[3].value.splitlines()[0] == "6 - <@42> - aglvet#0"
    assert embed.fields[0].inline is True
    assert embed.fields[1].inline is True
    assert embed.fields[2].inline is True


def test_action_embed_is_compact():
    service = _service()

    embed = service.build_action_embed("<@11> переименовал тикет.")

    assert embed.title is None
    assert embed.description == "<@11> переименовал тикет."
    assert embed.color.value == 0x2B2D31


def test_permission_builder_replaces_staff_roles_after_conversion():
    service = _service()
    guild = _FakeGuild()
    creator = _FakePrincipal(42)
    extra_member = _FakePrincipal(77)
    existing = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        guild.me: discord.PermissionOverwrite(view_channel=True),
        creator: discord.PermissionOverwrite(view_channel=True),
        extra_member: discord.PermissionOverwrite(view_channel=True),
        guild.get_role(int(MOD_ROLE_ID)): discord.PermissionOverwrite(view_channel=True),
        guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)): discord.PermissionOverwrite(view_channel=True),
        guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)): discord.PermissionOverwrite(view_channel=True),
    }

    overwrites = service._build_ticket_overwrites(
        guild,
        creator,
        TICKET_SPECS["admin_complaint"],
        state="closed",
        existing_overwrites=existing,
    )

    assert guild.get_role(int(MOD_ROLE_ID)) not in overwrites
    assert guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_1)) not in overwrites
    assert guild.get_role(int(REPORT_QUESTION_ACCESS_ROLE_ID_2)) not in overwrites
    assert guild.get_role(int(ADMIN_ROLE_ID)) in overwrites
    assert guild.get_role(int(APPEAL_ROLE_ID)) in overwrites
    assert extra_member in overwrites
    assert overwrites[creator].view_channel is False


def test_transcript_html_uses_discord_like_chat_layout():
    service = TranscriptService(SimpleNamespace())
    guild = SimpleNamespace(id=123, name="Example Guild")
    channel = SimpleNamespace(id=456, name="report-тикет-5000")

    class FakeAuthor:
        def __init__(self) -> None:
            self.display_avatar = SimpleNamespace(url="https://example.com/avatar.png")

        def __str__(self) -> str:
            return "aglvet#0"

    author = FakeAuthor()
    embed = discord.Embed(color=0x2B2D31)
    embed.add_field(name="Ваш никнейм:", value="```text\nPlayerOne\n```", inline=False)
    message = SimpleNamespace(
        author=author,
        content="Первое сообщение",
        embeds=[embed],
        attachments=[],
        created_at=datetime(2026, 3, 22, 13, 0, 0),
    )
    html = service._build_html(
        guild=guild,
        ticket=TicketRecord(
            id="1",
            guild_id="10",
            number=5000,
            type="report",
            creator_id="42",
            channel_id="100",
            state="open",
            created_at=datetime(2026, 3, 22, 12, 0, 0),
        ),
        channel=channel,
        messages=[message],
        participants=[TranscriptParticipant(user_id="42", user_name="aglvet#0", avatar_url=None, message_count=1)],
        saved_attachments=0,
        skipped_attachments=0,
    )

    assert "&lt;Server-Info&gt;" in html
    assert "&lt;User-Info&gt;" in html
    assert "&lt;Base-Transcript&gt;" in html
    assert "class='chat-wrap'" in html
    assert "class='chat'" in html
    assert "class='message'" in html
    assert "class='chat-title'" in html
    assert "class='code'" in html
    assert "report-тикет-5000" in html
    assert "<!--  Developed by impresent (aglvet) =) -->" in html
