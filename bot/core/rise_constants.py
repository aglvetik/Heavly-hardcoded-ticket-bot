"""Central hardcoded constants for the single-server RISE ticket bot.

This file is the first place to edit when the server owner needs to change:
- Discord IDs (roles/channels)
- ticket texts and labels
- transcript routing
- ticket numbering starts
- limits and deploy defaults
"""

from __future__ import annotations

from dataclasses import dataclass

import discord


DISCORD_TOKEN_ENV_KEYS = ("DISCORD_TOKEN", "BOT_TOKEN")
APPLICATION_ID_ENV_KEYS = ("APPLICATION_ID", "DISCORD_APPLICATION_ID")
COMMAND_SYNC_GUILD_ENV_KEY = "COMMAND_SYNC_GUILD_ID"
LOG_LEVEL_ENV_KEY = "LOG_LEVEL"
DATABASE_URL_ENV_KEY = "DATABASE_URL"
LEGACY_DATABASE_URL_ENV_KEY = "TICKET_BOT_DATABASE_URL"

DEFAULT_DATABASE_URL = "sqlite:///./tickets.db"



RULES_CHANNEL_ID = "1289313658383372349" # канал с правилами ссылка на котоырй будет в главной панели для создания тикетов

PANEL_CHANNEL_ID = "1126174907236093983" # канал где будет висеть главная панель для создания тикетов (тикет админам)


REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID = "1126175383545446440" #транскрипты жалоб и других вопросов

VIP_TRANSCRIPT_CHANNEL_ID = "1219563899485949952" #транскрипты по VIP вопросам

HR_TRANSCRIPT_CHANNEL_ID = "1187087317794566216" #транскрипты по вопросам стать админом

APPEAL_TRANSCRIPT_CHANNEL_ID = "1187088049742544927" #транскрипты по жалобам на админов и апелляциям

EVENT_TRANSCRIPT_CHANNEL_ID = "1142175100360200252" #транскрипты по вопросам стать ивентером


# роли которые видят все тикеты
# Active production guild/channel IDs.
# If you need to change live routing later, edit this block first.
SERVER_ID = "1068572760495902771"
RULES_CHANNEL_ID = "1289313658383372349"
PANEL_CHANNEL_ID = "1289313658383372349"
TICKET_CATEGORY_ID = "1125936667484749835"
# Separate category used only for HR/admin-application tickets.
HR_TICKET_CATEGORY_ID = "1120273719034658917"
REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID = "1126175383545446440"
EVENT_TRANSCRIPT_CHANNEL_ID = "1142175100360200252"
HR_TRANSCRIPT_CHANNEL_ID = "1187087317794566216"
VIP_TRANSCRIPT_CHANNEL_ID = "1219563899485949952"
APPEAL_TRANSCRIPT_CHANNEL_ID = "1187088049742544927"
# Active production role IDs.
# Per-type ping/access rules below are the authoritative routing used by the runtime.
ADMIN_ROLE_ID = "1074748258464833618"
# модератор и стажер
MOD_ROLE_ID = "1076967711369859083"
REPORT_QUESTION_ACCESS_ROLE_ID_1 = "1068960464572260495"
REPORT_QUESTION_ACCESS_ROLE_ID_2 = "1068960464572260495"
MOD_WORK_ROLE_IDS = [
    MOD_ROLE_ID,
    REPORT_QUESTION_ACCESS_ROLE_ID_1,
    REPORT_QUESTION_ACCESS_ROLE_ID_2,
]
# HR
HR_ROLE_ID = "1089258012092403845"
# вип смотритель
VIP_ROLE_ID = "1099368069186474045"
# администратор
APPEAL_ROLE_ID = "1325826587912048670"
# Head event master
EVENT_ROLE_ID = "1075508916080873584"
# Head event master
EVENT_TICKET_VIEW_ROLE_ID = EVENT_ROLE_ID
# Roles with guaranteed access to every ticket type.
# Keep empty unless you intentionally want a global super-access role above per-type access.
GLOBAL_ALL_TICKETS_ROLE_IDS: list[str] = [ADMIN_ROLE_ID]

# Per-ticket-type ping/access rules used by ticket creation, permissions, and /changegroup refresh.
TICKET_TYPE_ROLE_RULES = {
    "report": {
        "visible_name": "Жалоба на игрока",
        "ping_role_ids": [MOD_ROLE_ID, ADMIN_ROLE_ID],
        "work_role_ids": [*MOD_WORK_ROLE_IDS],
    },
    "question": {
        "visible_name": "Другие вопросы",
        "ping_role_ids": [MOD_ROLE_ID, ADMIN_ROLE_ID],
        "work_role_ids": [*MOD_WORK_ROLE_IDS],
    },
    "vip": {
        "visible_name": "VIP-Статус",
        "ping_role_ids": [VIP_ROLE_ID],
        "work_role_ids": [VIP_ROLE_ID],
    },
    "admin_complaint": {
        "visible_name": "Апелляция / Жалоба на админа",
        # Ping both the main admin role and the appeal/helper role on ticket creation.
        "ping_role_ids": [ADMIN_ROLE_ID, APPEAL_ROLE_ID],
        "work_role_ids": [APPEAL_ROLE_ID],
    },
    "hr": {
        "visible_name": "Стать админом",
        "ping_role_ids": [HR_ROLE_ID],
        "work_role_ids": [HR_ROLE_ID],
    },
    "event": {
        "visible_name": "Стать ивентером",
        "ping_role_ids": [EVENT_ROLE_ID],
        "work_role_ids": [EVENT_ROLE_ID],
    },
}


def _dedupe_role_ids(role_ids: list[str]) -> list[str]:
    ordered: list[str] = []
    for role_id in role_ids:
        if role_id not in ordered:
            ordered.append(role_id)
    return ordered


def get_ping_role_ids(ticket_type: str) -> list[str]:
    return _dedupe_role_ids(list(TICKET_TYPE_ROLE_RULES[ticket_type]["ping_role_ids"]))


def get_work_role_ids(ticket_type: str) -> list[str]:
    return _dedupe_role_ids(list(TICKET_TYPE_ROLE_RULES[ticket_type]["work_role_ids"]))


def get_all_effective_access_role_ids(ticket_type: str) -> list[str]:
    return _dedupe_role_ids([*GLOBAL_ALL_TICKETS_ROLE_IDS, *get_work_role_ids(ticket_type)])


def get_category_id_for_ticket_type(ticket_type: str) -> str:
    """Return the target ticket category for the given hardcoded ticket type."""
    return HR_TICKET_CATEGORY_ID if ticket_type == "hr" else TICKET_CATEGORY_ID

# All roles that may appear in ticket permission overwrites and must be cleaned up on regroup/reconcile.
STAFF_ROLE_IDS = set(GLOBAL_ALL_TICKETS_ROLE_IDS)
for _role_rule in TICKET_TYPE_ROLE_RULES.values():
    STAFF_ROLE_IDS.update(_role_rule["work_role_ids"])


# Fixed server display name used in transcript metadata/header.
SERVER_DISPLAY_NAME = "RISE-S.RU┃РУССКИЙ РАССВЕТ"
# Shared RISE logo used in panel branding and embed footers.
BRAND_IMAGE_URL = (
    "https://media.discordapp.net/attachments/1175760030096691273/"
    "1175766992519704618/RISE_LOGO_1.png?ex=69bf3097&is=69bddf17&"
    "hm=37c01b00a86bc0d78c1d01ac342daa3688491716e2214a80440b6777fb75906e&="
    "&format=webp&quality=lossless&width=1006&height=1006"
)


# Main panel copy shown in the public support channel.
PANEL_TITLE = "Связь с администрацией"
PANEL_DESCRIPTION = (
    "### Связь с администрацией\n"
    "## Есть вопросы или идеи? Мы рады помочь!\n"
    "### Если у вас возникла сложная ситуация, предложение или идея — мы обязательно разберёмся с любым вашим запросом.\n"
    f"### 🔹 Перед началом рекомендуем ознакомиться с каналом <#{RULES_CHANNEL_ID}>, где подробно расписаны основные правила поведения на нашем сервере.\n"
    "### ⛔ Обязательно приложите доказательства к Вашей жалобе (откат или скриншоты).\n"
    "### 📩 support@rise-s.ru\n"
    "## Нажмите на нужную вам кнопку:"
)
# Small footer under the public panel.
PANEL_FOOTER = "Поддержка игровых серверов RISE-S"
# Green accent used by the public panel.
PANEL_ACCENT_COLOR = 0x3BA55D

# Footer shared by all ticket type embeds after ticket creation.
TICKET_EMBED_FOOTER = "Поддержка игровых серверов RISE"
# Prefix used when any ticket channel enters the closed state.
CLOSED_CHANNEL_PREFIX = "закрытый-"

# Neutral dark block color used for answer embeds, closed-state UI, and action notices.
NEUTRAL_BLOCK_COLOR = 0x2B2D31
# Compact action notice color used for slash-command notices in ticket channels.
ACTION_NOTICE_COLOR = 0x2B2D31


# Generic fallback text when a callback/command raises a blank exception.
GENERIC_ACTION_ERROR_TEXT = "Не удалось выполнить действие. Попробуйте ещё раз."
CLOSE_CONFIRM_OPEN_FAILED_TEXT = "Не удалось открыть подтверждение закрытия. Попробуйте ещё раз."
# Error shown when a command is used outside the guild.
SERVER_ONLY_COMMAND_TEXT = "Эта команда работает только на сервере."
# Error shown when a command is used by someone outside the allowed staff roles.
STAFF_ONLY_COMMAND_TEXT = "Команда доступна только команде проекта."
# Error shown when a slash command is used outside a ticket channel.
TICKET_CHANNEL_ONLY_TEXT = "Эта команда работает только внутри канала тикета."
# Error shown when a ticket record is missing from storage.
TICKET_NOT_FOUND_TEXT = "Тикет не найден."
# Error shown when Discord guild cache does not contain the target guild.
GUILD_NOT_FOUND_TEXT = "Сервер не найден в кэше бота."
# Error shown when the target Discord ticket channel no longer exists.
TICKET_CHANNEL_NOT_FOUND_TEXT = "Канал тикета не найден."
# Error shown when the bot member is not ready in the guild cache.
BOT_NOT_READY_TEXT = "Бот пока не готов к работе на сервере."
# Error shown when the transcript destination channel is missing.
TRANSCRIPT_CHANNEL_NOT_FOUND_TEXT = "Канал для транскриптов не найден."
# Error shown when SteamID64 validation fails in modals.
STEAM_ID_VALIDATION_TEXT = "SteamID64 должен состоять из 17 цифр."
# Error shown when DISCORD_TOKEN is missing on startup.
MISSING_DISCORD_TOKEN_TEXT = "Не задан DISCORD_TOKEN."
# Log warning text emitted when startup backs up an old SQLite schema and recreates a fresh one.
SQLITE_SCHEMA_WARNING_TEXT = "Обнаружена старая схема SQLite. Создан backup и будет поднята новая минимальная база."
# Error shown when /changegroup targets the current category again.
TICKET_ALREADY_IN_CATEGORY_TEXT = "Тикет уже находится в этой категории."
# Error shown when /rename receives an empty or invalid new channel name.
EMPTY_CHANNEL_NAME_TEXT = "Укажите новое название канала."
# Error shown when the bot cannot recover the main open-control message.
OPEN_CONTROL_RESTORE_FAILED_TEXT = "Не удалось восстановить управляющее сообщение тикета."


# Per-user abuse limits enforced before ticket creation.
MAX_OPEN_TICKETS_PER_USER = 3
MAX_TOTAL_TICKETS_PER_USER = 6
# Message shown when a user already has too many open tickets.
OPEN_TICKET_LIMIT_TEXT = "У вас уже открыто максимальное количество тикетов."
# Message shown when a user reaches the total non-deleted ticket limit.
TOTAL_TICKET_LIMIT_TEXT = "Вы достигли общего лимита тикетов. Дождитесь, пока администрация удалит старые тикеты."

# Maximum attachment size copied into transcript metadata accounting.
MAX_TRANSCRIPT_ATTACHMENT_SIZE = 25 * 1024 * 1024


# Stable hidden signature embedded near the bottom of every HTML transcript.
TRANSCRIPT_EASTER_EGG_COMMENT = "<!--  Developed by impresent (aglvet) =) -->"


# Known Discord interaction/network race-condition error codes that should not spam stack traces.
KNOWN_INTERACTION_ERROR_CODES = {10003, 10008, 10062}


# Lifecycle text shown to staff/users in ticket channels.
TICKET_ALREADY_CLOSED_TEXT = "Тикет уже закрыт."
TICKET_ALREADY_OPEN_TEXT = "Тикет уже открыт."
TRANSCRIPT_STATUS_SAVING = "Transcript saving"
TRANSCRIPT_STATUS_UPDATED = "Транскрипт обновлён."
TRANSCRIPT_SENT_TEMPLATE = "Transcript sent to <@{creator_id}>"
CLOSE_NOTICE_TEMPLATE = "Тикет закрыт <@{creator_id}>"
CLOSED_STATE_BLOCK_TEXT = (
    'Игрок более не видит данное сообщение и сам тикет.\n'
    'Скройте тикет нажав на кнопку "Убрать тикет".'
)


# Shared button labels/emojis for the live ticket lifecycle UI.
OPEN_CLOSE_BUTTON_LABEL = "Закрыть"
OPEN_CLOSE_BUTTON_EMOJI = "🔒"
CLOSE_CONFIRM_QUESTION_TEXT = "Вы уверены, что хотите закрыть тикет?"
CLOSE_CONFIRM_BUTTON_LABEL = "Закрыть"
CLOSE_CANCEL_BUTTON_LABEL = "Отменить"
REOPEN_BUTTON_LABEL = "Переоткрыть тикет"
REOPEN_BUTTON_EMOJI = "🔓"
DELETE_BUTTON_LABEL = "Убрать тикет"
DELETE_BUTTON_EMOJI = "⛔"


# Short ephemeral confirmations used by ticket buttons and slash commands.
TICKET_CREATED_TEMPLATE = "✔ Тикет создан: <#{channel_id}>"
TICKET_CLOSED_CONFIRMATION_TEXT = "Тикет закрыт."
TICKET_REOPENED_CONFIRMATION_TEXT = "Тикет переоткрыт."
TICKET_DELETED_CONFIRMATION_TEXT = "Тикет удалён."
CLOSE_CANCELLED_CONFIRMATION_TEXT = "Отмена."
GROUP_UPDATED_CONFIRMATION_TEXT = "Категория тикета обновлена."
TRANSCRIPT_EXPORTED_CONFIRMATION_TEMPLATE = (
    "Транскрипт отправлен в <#{channel_id}> и в личные сообщения игроку."
)
CHANNEL_RENAMED_CONFIRMATION_TEMPLATE = "Канал переименован в `{name}`."
MEMBER_ADDED_CONFIRMATION_TEMPLATE = "{member} добавлен в тикет."
MEMBER_REMOVED_CONFIRMATION_TEMPLATE = "{member} убран из тикета."


# Short compact ticket-channel notices emitted after slash command usage.
ACTION_ADD_MEMBER_TEMPLATE = "{moderator} добавил {member} в тикет."
ACTION_REMOVE_MEMBER_TEMPLATE = "{moderator} удалил {member} из тикета."
ACTION_RENAME_TEMPLATE = "{moderator} переименовал тикет."
ACTION_TRANSCRIPT_TEMPLATE = "{moderator} сохранил транскрипт."
ACTION_CHANGEGROUP_TEMPLATE = '{moderator} перевёл тикет в категорию "{category}".'


# Transcript summary embed field labels and fallbacks.
SUMMARY_FIELD_CREATOR = "Создатель тикета"
SUMMARY_FIELD_TICKET_NAME = "Название тикета"
SUMMARY_FIELD_CATEGORY = "Категория"
SUMMARY_FIELD_PARTICIPANTS = "Участники тикета"
PARTICIPANTS_NOT_FOUND_TEXT = "Участники не найдены."


# Slash-command descriptions and parameter labels for the runtime moderation surface.
COMMAND_DESCRIPTION_CLOSE = "Закрыть текущий тикет"
COMMAND_DESCRIPTION_DELETE = "Удалить текущий тикет"
COMMAND_DESCRIPTION_ADD = "Добавить участника в тикет"
COMMAND_DESCRIPTION_REMOVE = "Убрать участника из тикета"
COMMAND_DESCRIPTION_TRANSCRIPT = "Выгрузить транскрипт текущего тикета"
COMMAND_DESCRIPTION_RENAME = "Переименовать канал текущего тикета"
COMMAND_DESCRIPTION_CHANGEGROUP = "Перевести тикет в другую категорию"
COMMAND_PARAM_MEMBER = "участник"
COMMAND_PARAM_NAME = "название"
COMMAND_PARAM_CHANNEL = "тикет"
COMMAND_PARAM_GROUP = "группа"
COMMAND_PARAM_CHANNEL_DESCRIPTION = "Какой тикет перевести"
COMMAND_PARAM_GROUP_DESCRIPTION = "Во что перевести тикет"


# Channel edit reasons visible in the Discord audit log.
AUDIT_REASON_CREATE_TICKET = "Создание тикета RISE"
AUDIT_REASON_CLOSE_TICKET = "Закрытие тикета RISE"
AUDIT_REASON_REOPEN_TICKET = "Переоткрытие тикета RISE"
AUDIT_REASON_DELETE_TICKET = "Удаление тикета RISE"
AUDIT_REASON_CHANGE_GROUP = "Смена категории тикета RISE"
AUDIT_REASON_RENAME_TICKET = "Переименование тикета RISE"
AUDIT_REASON_SYNC_OPEN = "Синхронизация open-состояния тикета RISE"
AUDIT_REASON_SYNC_CLOSED = "Синхронизация closed-состояния тикета RISE"


# Slash-command conversion dropdown order and user-facing labels.
CHANGEGROUP_TARGET_ORDER = ("report", "appeal", "hr", "other", "vip")
CHANGEGROUP_CHOICES = (
    ("Жалоба на игрока", "report"),
    ("Апелляция / Жалоба на админа", "appeal"),
    ("Стать админом", "hr"),
    ("Другие вопросы", "other"),
    ("VIP-Статус", "vip"),
)
# Mapping from slash-command value to internal ticket type key and final user-facing category label.
CHANGEGROUP_TARGETS = {
    "report": ("report", "Жалоба на игрока"),
    "appeal": ("admin_complaint", "Апелляция / Жалоба на админа"),
    "hr": ("hr", "Стать админом"),
    "other": ("question", "Другие вопросы"),
    "vip": ("vip", "VIP-Статус"),
}


@dataclass(slots=True, frozen=True)
class TicketSpec:
    key: str
    button_label: str
    button_emoji: str
    button_style: discord.ButtonStyle
    row: int
    counter_start: int
    channel_prefix: str
    channel_number_width: int
    embed_title: str | None
    embed_description: str
    embed_color: int
    mention_roles: tuple[str, ...]
    transcript_channel_id: str
    modal_title: str
    fields: tuple[tuple[str, str, bool, discord.TextStyle, int], ...]
    category_label: str
    mention_message_template: str


# Shared help text reused by the compact embeds for most ticket types.
STANDARD_TICKET_HELP_TEXT = (
    "Пожалуйста сообщите нам о любых уточнениях, если они имеются.\n"
    "Когда ваш вопрос будет решен, нажмите на 🔒, чтобы закрыть тикет."
)

# Long embed body used only for admin complaint tickets.
ADMIN_COMPLAINT_EMBED_TEXT = (
    "### Жалоба на админа\n"
    "Жалоба на административный персонал рассматривается исключительно Главным Администратором и Помощниками. "
    "Другие члены администрации не видят данный тикет. Пожалуйста расскажите подробно о ситуации, что случилось?\n\n"
    "Пожалуйста сообщите нам о любых уточнениях, если они имеются.\n"
    "Когда ваш вопрос будет решен, нажмите на 🔒, чтобы закрыть тикет."
)

# Compact embed body used only for event application tickets.
EVENT_EMBED_TEXT = (
    "### Стать ивентером\n"
    "Пожалуйста сообщите нам о любых уточнениях, если они имеются.\n"
    "Когда ваш вопрос будет решен, нажмите на 🔒, чтобы закрыть тикет."
)


# Starting values for ticket numbering.
# These values are used only when a counter is created for the first time in the database.
# If you migrate this bot to an already-live server, update these numbers manually before launch
# so new tickets continue from the correct current numbering.
TICKET_COUNTER_START: dict[str, int] = {
    "report": 5000,
    "question": 1950,
    "admin_complaint": 700,
    "vip": 1250,
    "hr": 650,
    "event": 40,
}


TICKET_SPECS: dict[str, TicketSpec] = {
    "report": TicketSpec(
        key="report",
        button_label="Создать жалобу",
        button_emoji="⛔",
        button_style=discord.ButtonStyle.danger,
        row=0,
        counter_start=TICKET_COUNTER_START["report"],
        channel_prefix="report-тикет-",
        channel_number_width=0,
        embed_title="Жалобы",
        embed_description=STANDARD_TICKET_HELP_TEXT,
        embed_color=0xE74C3C,
        mention_roles=(ADMIN_ROLE_ID, MOD_ROLE_ID, REPORT_QUESTION_ACCESS_ROLE_ID_1, REPORT_QUESTION_ACCESS_ROLE_ID_2),
        transcript_channel_id=REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID,
        modal_title="Создать жалобу",
        fields=(
            ("Ваш никнейм:", "Никнейм", True, discord.TextStyle.short, 64),
            ("Никнейм нарушителя:", "Кто нарушил?", True, discord.TextStyle.short, 64),
            ("На каком сервере произошло нарушение?", "Номер сервера", False, discord.TextStyle.short, 32),
            ("Опишите суть вашей жалобы:", "Что случилось?", True, discord.TextStyle.paragraph, 1000),
        ),
        category_label="Создать жалобу",
        mention_message_template=(
            "{user}, спасибо за обращение!\n"
            "{staff}, ответит вам в ближайшее время."
        ),
    ),
    "vip": TicketSpec(
        key="vip",
        button_label="VIP-Статус",
        button_emoji="⭐",
        button_style=discord.ButtonStyle.success,
        row=0,
        counter_start=TICKET_COUNTER_START["vip"],
        channel_prefix="vip-ticket-",
        channel_number_width=0,
        embed_title="VIP-Статус",
        embed_description=STANDARD_TICKET_HELP_TEXT,
        embed_color=0xF1C40F,
        mention_roles=(VIP_ROLE_ID,),
        transcript_channel_id=VIP_TRANSCRIPT_CHANNEL_ID,
        modal_title="VIP-Статус",
        fields=(
            ("SteamID64:", "SteamID - 17 цифр", True, discord.TextStyle.short, 17),
            ("На каком сервере приобрели VIP?", "Номер сервера / Все сервера", False, discord.TextStyle.short, 64),
            ("Суть обращения:", "Что случилось?", True, discord.TextStyle.paragraph, 1000),
        ),
        category_label="VIP-Статус",
        mention_message_template=(
            "{user}, спасибо за обращение!\n"
            "{staff}, ответит вам в ближайшее время."
        ),
    ),
    "question": TicketSpec(
        key="question",
        button_label="Другие вопросы",
        button_emoji="❓",
        button_style=discord.ButtonStyle.secondary,
        row=1,
        counter_start=TICKET_COUNTER_START["question"],
        channel_prefix="тикет-",
        channel_number_width=0,
        embed_title="Прочие вопросы",
        embed_description=STANDARD_TICKET_HELP_TEXT,
        embed_color=0x4C956C,
        mention_roles=(ADMIN_ROLE_ID, MOD_ROLE_ID, REPORT_QUESTION_ACCESS_ROLE_ID_1, REPORT_QUESTION_ACCESS_ROLE_ID_2),
        transcript_channel_id=REPORT_QUESTION_TRANSCRIPT_CHANNEL_ID,
        modal_title="Другие вопросы",
        fields=(
            ("Ваш никнейм:", "Никнейм", True, discord.TextStyle.short, 64),
            ("Опишите суть вопроса:", "Какой вопрос?", True, discord.TextStyle.paragraph, 1000),
        ),
        category_label="Другие вопросы",
        mention_message_template=(
            "{user}, спасибо за обращение!\n"
            "{staff}, ответит вам в ближайшее время."
        ),
    ),
    "admin_complaint": TicketSpec(
        key="admin_complaint",
        button_label="Апелляция / Жалоба на админа",
        button_emoji="📄",
        button_style=discord.ButtonStyle.danger,
        row=1,
        counter_start=TICKET_COUNTER_START["admin_complaint"],
        channel_prefix="админ-жалоба-",
        channel_number_width=0,
        embed_title=None,
        embed_description=ADMIN_COMPLAINT_EMBED_TEXT,
        embed_color=0x2ECC71,
        mention_roles=(ADMIN_ROLE_ID, APPEAL_ROLE_ID),
        transcript_channel_id=APPEAL_TRANSCRIPT_CHANNEL_ID,
        modal_title="Жалоба на админа",
        fields=(
            ("Ваш никнейм:", "Никнейм", True, discord.TextStyle.short, 64),
            ("Опишите суть жалобы:", "Какой вопрос?", True, discord.TextStyle.paragraph, 1000),
        ),
        category_label="Жалоба на админа",
        mention_message_template=(
            "{user}, спасибо за обращение!\n"
            "{staff} ответит вам в ближайшее время."
        ),
    ),
    "event": TicketSpec(
        key="event",
        button_label="Стать ивентером",
        button_emoji="🎥",
        button_style=discord.ButtonStyle.primary,
        row=2,
        counter_start=TICKET_COUNTER_START["event"],
        channel_prefix="заявка-",
        channel_number_width=4,
        embed_title=None,
        embed_description=EVENT_EMBED_TEXT,
        embed_color=0x2ECC71,
        mention_roles=(EVENT_ROLE_ID,),
        transcript_channel_id=EVENT_TRANSCRIPT_CHANNEL_ID,
        modal_title="Стать ивентером",
        fields=(
            ("Ваше имя:", "Как вас зовут?", True, discord.TextStyle.short, 100),
            ("Ссылка на стим-профиль:", "Вставьте ссылку на профиль Steam", True, discord.TextStyle.short, 200),
            ("В каком городе проживаете?", "", False, discord.TextStyle.short, 100),
            ("В какие дни вы наиболее свободны?", "Пт/сб/вс", True, discord.TextStyle.short, 100),
        ),
        category_label="Стать ивентером",
        mention_message_template=(
            "{user}, спасибо за обращение!\n"
            "{staff} ответит вам в ближайшее время."
        ),
    ),
    "hr": TicketSpec(
        key="hr",
        button_label="Стать админом",
        button_emoji="💼",
        button_style=discord.ButtonStyle.primary,
        row=2,
        counter_start=TICKET_COUNTER_START["hr"],
        channel_prefix="hr-тикет-",
        channel_number_width=0,
        embed_title="Заявка в админы",
        embed_description=STANDARD_TICKET_HELP_TEXT,
        embed_color=0x3498DB,
        mention_roles=(HR_ROLE_ID,),
        transcript_channel_id=HR_TRANSCRIPT_CHANNEL_ID,
        modal_title="Стать админом",
        fields=(
            ("Ваш возраст:", "Возраст", True, discord.TextStyle.short, 16),
            ("Часовой пояс:", "Часовой пояс", True, discord.TextStyle.short, 32),
            ("Опыт в игре:", "Количество часов", True, discord.TextStyle.short, 64),
            ("SteamID64:", "SteamID - 17 цифр", True, discord.TextStyle.short, 17),
            (
                "Являетесь ли администратором другого проекта?",
                "Да (какого) / Нет",
                True,
                discord.TextStyle.paragraph,
                400,
            ),
        ),
        category_label="Стать админом",
        mention_message_template=(
            "{user}, спасибо за обращение!\n"
            "Наш {staff}, ответит вам в ближайшее время."
        ),
    ),
}


# Fixed visual row order for the six panel buttons.
MAIN_PANEL_BUTTON_ORDER = (
    "report",
    "vip",
    "question",
    "admin_complaint",
    "event",
    "hr",
)
