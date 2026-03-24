"""HTML transcript export for the hardcoded RISE ticket bot."""

from __future__ import annotations

from collections import defaultdict
from html import escape
import io

import discord

from bot.core.rise_constants import (
    GUILD_NOT_FOUND_TEXT,
    MAX_TRANSCRIPT_ATTACHMENT_SIZE,
    SERVER_DISPLAY_NAME,
    TICKET_CHANNEL_NOT_FOUND_TEXT,
    TICKET_SPECS,
    TRANSCRIPT_CHANNEL_NOT_FOUND_TEXT,
    TRANSCRIPT_EASTER_EGG_COMMENT,
)
from bot.services.ticket_service import (
    TicketRecord,
    TranscriptParticipant,
    TranscriptPayload,
    TranscriptSyncResult,
)

class TranscriptService:
    def __init__(self, bot: discord.Client) -> None:
        self.bot = bot

    async def export(self, ticket: TicketRecord) -> TranscriptSyncResult:
        guild = self.bot.get_guild(int(ticket.guild_id))
        if guild is None:
            raise ValueError(GUILD_NOT_FOUND_TEXT)
        channel = guild.get_channel(int(ticket.channel_id))
        if not isinstance(channel, discord.TextChannel):
            raise ValueError(TICKET_CHANNEL_NOT_FOUND_TEXT)

        messages: list[discord.Message] = []
        async for message in channel.history(limit=None, oldest_first=True):
            messages.append(message)

        counts: dict[str, int] = defaultdict(int)
        names: dict[str, str] = {}
        avatars: dict[str, str | None] = {}
        saved_attachments = 0
        skipped_attachments = 0
        for message in messages:
            author_id = str(message.author.id)
            counts[author_id] += 1
            names[author_id] = str(message.author)
            avatars[author_id] = str(message.author.display_avatar.url) if message.author.display_avatar else None
            for attachment in message.attachments:
                if attachment.size <= MAX_TRANSCRIPT_ATTACHMENT_SIZE:
                    saved_attachments += 1
                else:
                    skipped_attachments += 1

        participants = [
            TranscriptParticipant(
                user_id=user_id,
                user_name=names[user_id],
                avatar_url=avatars[user_id],
                message_count=counts[user_id],
            )
            for user_id in sorted(counts, key=lambda item: (-counts[item], names[item].lower()))
        ]

        creator = self.bot.get_user(int(ticket.creator_id))
        creator_name = str(creator) if creator is not None else next(
            (person.user_name for person in participants if person.user_id == ticket.creator_id),
            f"User {ticket.creator_id}",
        )
        creator_avatar_url = str(creator.display_avatar.url) if creator and creator.display_avatar else next(
            (person.avatar_url for person in participants if person.user_id == ticket.creator_id),
            None,
        )

        filename = f"rise-{ticket.type}-{ticket.number}.html"
        payload = TranscriptPayload(
            filename=filename,
            destination_channel_id=TICKET_SPECS[ticket.type].transcript_channel_id,
            participants=participants,
            total_messages=len(messages),
            channel_name=channel.name,
            category_name=channel.category.name if channel.category else None,
            creator_name=creator_name,
            creator_avatar_url=creator_avatar_url,
        )
        html_bytes = self._build_html(
            guild=guild,
            ticket=ticket,
            channel=channel,
            messages=messages,
            participants=participants,
            saved_attachments=saved_attachments,
            skipped_attachments=skipped_attachments,
        ).encode("utf-8")

        summary_embed = self.bot.ticket_service.build_transcript_summary_embed(ticket, payload)
        destination_channel = guild.get_channel(int(payload.destination_channel_id))
        if not isinstance(destination_channel, discord.TextChannel):
            raise ValueError(TRANSCRIPT_CHANNEL_NOT_FOUND_TEXT)

        had_existing = bool(ticket.transcript_message_id or ticket.dm_message_id)
        transcript_message = await self._sync_message(
            channel=destination_channel,
            message_id=ticket.transcript_message_id,
            previous_channel_id=ticket.transcript_channel_id,
            file_bytes=html_bytes,
            filename=filename,
            embed=summary_embed,
        )

        dm_message: discord.Message | None = None
        dm_channel_id: str | None = None
        try:
            user = creator or await self.bot.fetch_user(int(ticket.creator_id))
            dm_channel = user.dm_channel or await user.create_dm()
            dm_channel_id = str(dm_channel.id)
            dm_message = await self._sync_message(
                channel=dm_channel,
                message_id=ticket.dm_message_id,
                previous_channel_id=ticket.dm_channel_id,
                file_bytes=html_bytes,
                filename=filename,
                embed=summary_embed,
            )
            dm_channel_id = str(dm_message.channel.id)
        except Exception:
            dm_message = None

        return TranscriptSyncResult(
            payload=payload,
            transcript_channel_id=str(transcript_message.channel.id),
            transcript_message_id=str(transcript_message.id),
            dm_channel_id=dm_channel_id,
            dm_message_id=str(dm_message.id) if dm_message is not None else ticket.dm_message_id,
            refreshed=had_existing,
        )

    async def _sync_message(
        self,
        *,
        channel,
        message_id: str | None,
        previous_channel_id: str | None,
        file_bytes: bytes,
        filename: str,
        embed: discord.Embed,
    ) -> discord.Message:
        target_channel_id = str(channel.id)
        if message_id and previous_channel_id == target_channel_id:
            try:
                message = await channel.fetch_message(int(message_id))
            except (ValueError, discord.NotFound, discord.Forbidden, discord.HTTPException):
                message = None
            if message is not None:
                return await message.edit(
                    attachments=[discord.File(fp=io.BytesIO(file_bytes), filename=filename)],
                    embed=embed,
                )

        if message_id and previous_channel_id and previous_channel_id != target_channel_id:
            await self._delete_existing_message(previous_channel_id, message_id)

        return await channel.send(
            file=discord.File(fp=io.BytesIO(file_bytes), filename=filename),
            embed=embed,
        )

    async def _delete_existing_message(self, channel_id: str, message_id: str) -> bool:
        guild = self.bot.guilds[0] if self.bot.guilds else None
        if guild is None:
            return False
        old_channel = guild.get_channel(int(channel_id))
        if old_channel is None or not hasattr(old_channel, "fetch_message"):
            return False
        try:
            message = await old_channel.fetch_message(int(message_id))
        except (ValueError, discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False
        try:
            await message.delete()
            return True
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            return False

    def _build_html(
        self,
        *,
        guild: discord.Guild,
        ticket: TicketRecord,
        channel: discord.TextChannel,
        messages: list[discord.Message],
        participants: list[TranscriptParticipant],
        saved_attachments: int,
        skipped_attachments: int,
    ) -> str:
        user_lines = "\n".join(
            f"{person.message_count} - {escape(person.user_name)} ({person.user_id})"
            for person in participants
        ) or "0 - Не найдено"
        server_info = (
            f"Server: {escape(SERVER_DISPLAY_NAME)} ({guild.id})\n"
            f"Channel: {escape(channel.name)} ({channel.id})\n"
            f"Messages: {len(messages)}\n"
            f"Attachments Saved: {saved_attachments}\n"
            f"Attachments Skipped: {skipped_attachments}"
            f"{' (due maximum file size limits.)' if skipped_attachments else ''}"
        )
        transcript_body = "".join(self._message_block(message) for message in messages) or (
            "<article class='empty'>Сообщений в тикете не найдено.</article>"
        )

        return (
            "<!doctype html>"
            "<html lang='ru'>"
            "<head>"
            "<meta charset='utf-8'>"
            f"<title>Транскрипт {escape(channel.name)}</title>"
            "<style>"
            ":root{color-scheme:dark;--page:#1e1f22;--bg:#313338;--surface:#2b2d31;--surface-2:#232428;--surface-3:#1f2124;--line:#1a1b1e;"
            "--text:#dbdee1;--muted:#949ba4;--accent:#33d6c8;--green:#57f287;--blue:#1f6feb;}"
            "*{box-sizing:border-box}"
            "body{margin:0;background:var(--page);color:var(--text);font:14px/1.45 'gg sans','Segoe UI',Arial,sans-serif;padding:24px;}"
            ".shell{max-width:960px;margin:0 auto;display:grid;gap:12px}"
            ".block{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:14px 16px}"
            ".block h2{margin:0 0 8px;font-size:13px;color:var(--accent);letter-spacing:.02em}"
            ".meta-pre{margin:0;white-space:pre-wrap;font:12px/1.55 Consolas,'Cascadia Code',monospace;color:var(--text)}"
            ".chat-wrap{background:var(--bg);border:1px solid var(--line);border-radius:16px;overflow:hidden}"
            ".chat-head{padding:12px 16px;border-bottom:1px solid var(--line);background:rgba(255,255,255,.02)}"
            ".chat-title{font-size:16px;font-weight:700;color:#f2f3f5}.chat-sub{margin-top:2px;font-size:12px;color:var(--muted)}"
            ".chat{padding:10px 0}"
            ".message{display:grid;grid-template-columns:52px 1fr;gap:12px;padding:10px 16px 10px 20px}"
            ".message:hover{background:rgba(255,255,255,.025)}"
            ".avatar{width:40px;height:40px;border-radius:50%;object-fit:cover;background:#111214}"
            ".fallback{display:grid;place-items:center;font-weight:700;color:var(--accent)}"
            ".content{display:grid;gap:4px;min-width:0}"
            ".meta{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}"
            ".name{font-weight:600;color:#f2f3f5}"
            ".stamp{font-size:12px;color:var(--muted)}"
            ".body{word-break:break-word;color:var(--text)}"
            ".text{white-space:pre-wrap}"
            ".extras{display:grid;gap:8px;margin-top:4px}"
            ".embed-card,.attachment-card{max-width:720px;background:var(--surface-2);border-left:4px solid var(--blue);border-radius:8px;padding:10px 12px;box-shadow:inset 0 0 0 1px rgba(255,255,255,.03)}"
            ".embed-title,.attachment-title{font-weight:600;color:#f2f3f5;margin-bottom:4px}"
            ".embed-fields{display:grid;gap:10px;margin-top:8px}"
            ".embed-field{display:grid;gap:4px}"
            ".embed-field-name{font-size:12px;font-weight:600;color:#f2f3f5}"
            ".embed-field-value{color:var(--text)}"
            ".code{margin:0;background:var(--surface-3);border:1px solid rgba(255,255,255,.06);border-radius:6px;padding:10px 12px;"
            "white-space:pre-wrap;font:12px/1.5 Consolas,'Cascadia Code',monospace;color:var(--text)}"
            ".attachment-card{border-left-color:var(--green)}"
            ".attachment-card img{max-width:320px;max-height:240px;border-radius:8px;display:block;margin-top:8px}"
            "a{color:var(--green);text-decoration:none}a:hover{text-decoration:underline}"
            ".empty{padding:16px 18px;color:var(--muted)}"
            "</style>"
            "</head>"
            "<body>"
            "<main class='shell'>"
            "<section class='block'>"
            "<h2>&lt;Server-Info&gt;</h2>"
            f"<pre class='meta-pre'>{escape(server_info)}</pre>"
            "</section>"
            "<section class='block'>"
            "<h2>&lt;User-Info&gt;</h2>"
            f"<pre class='meta-pre'>{escape(user_lines)}</pre>"
            "</section>"
            "<section class='block'>"
            "<h2>&lt;Base-Transcript&gt;</h2>"
            "</section>"
            "<section class='chat-wrap'>"
            f"<div class='chat-head'><div class='chat-title'>{escape(channel.name)}</div>"
            f"<div class='chat-sub'>{escape(SERVER_DISPLAY_NAME)} • {len(messages)} сообщений</div></div>"
            f"<section class='chat'>{transcript_body}</section>"
            "</section>"
            "</main>"
            f"{TRANSCRIPT_EASTER_EGG_COMMENT}"
            "</body>"
            "</html>"
        )

    def _message_block(self, message: discord.Message) -> str:
        author_name = str(message.author)
        avatar_url = str(message.author.display_avatar.url) if message.author.display_avatar else ""
        avatar = (
            f"<img class='avatar' src='{escape(avatar_url)}' alt='avatar'>"
            if avatar_url
            else "<div class='avatar fallback'>RISE</div>"
        )
        body = self._rich_text(message.content)
        embed_items = "".join(self._embed_card(embed) for embed in message.embeds)
        attachment_items = "".join(self._attachment_card(attachment) for attachment in message.attachments)
        extras = ""
        body_html = f"<div class='body'>{body}</div>" if body else ""
        if embed_items or attachment_items:
            extras = f"<div class='extras'>{embed_items}{attachment_items}</div>"
        return (
            "<article class='message'>"
            f"{avatar}"
            "<div class='content'>"
            f"<div class='meta'><span class='name'>{escape(author_name)}</span>"
            f"<span class='stamp'>{escape(message.created_at.strftime('%d.%m.%Y %H:%M:%S UTC'))}</span></div>"
            f"{body_html}"
            f"{extras}"
            "</div>"
            "</article>"
        )

    def _embed_card(self, embed: discord.Embed) -> str:
        accent = f"#{embed.color.value:06x}" if embed.color else "var(--blue)"
        title_html = f"<div class='embed-title'>{escape(embed.title)}</div>" if embed.title else ""
        description_html = self._rich_text(embed.description)
        field_lines = "".join(
            "<div class='embed-field'>"
            f"<div class='embed-field-name'>{escape(field.name)}</div>"
            f"<div class='embed-field-value'>{self._rich_text(field.value)}</div>"
            "</div>"
            for field in embed.fields[:10]
        )
        description_block = f"<div class='body'>{description_html}</div>" if description_html else ""
        fields_block = f"<div class='embed-fields'>{field_lines}</div>" if field_lines else ""
        return (
            f"<div class='embed-card' style='border-left-color:{accent}'>"
            f"{title_html}"
            f"{description_block}"
            f"{fields_block}"
            "</div>"
        )

    def _attachment_card(self, attachment: discord.Attachment) -> str:
        preview = ""
        if attachment.content_type and attachment.content_type.startswith("image/"):
            preview = f"<img src='{escape(attachment.url)}' alt='{escape(attachment.filename or 'attachment')}'>"
        return (
            "<div class='attachment-card'>"
            "<div class='attachment-title'>Вложение</div>"
            f"<a href='{escape(attachment.url)}'>{escape(attachment.filename or attachment.url)}</a>"
            f"{preview}"
            "</div>"
        )

    def _rich_text(self, value: str | None) -> str:
        if not value:
            return ""
        text = value.strip("\n")
        if not text:
            return ""
        if text.startswith("```") and text.endswith("```"):
            lines = text.splitlines()
            code = "\n".join(lines[1:-1]) if len(lines) >= 3 else text.strip("`")
            return f"<pre class='code'>{escape(code)}</pre>"
        return f"<div class='text'>{escape(text).replace(chr(10), '<br>')}</div>"
