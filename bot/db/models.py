"""Minimal database layer for the hardcoded RISE ticket bot."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import shutil
import sqlite3
from uuid import uuid4

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class GuildModel(Base):
    __tablename__ = "guilds"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)


class CounterModel(Base):
    __tablename__ = "counters"

    key: Mapped[str] = mapped_column(String(16), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, nullable=False)


class TicketModel(Base):
    __tablename__ = "tickets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    guild_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    creator_id: Mapped[str] = mapped_column(String(32), nullable=False)
    channel_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="open", index=True)
    action_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    close_confirm_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    close_notice_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    close_progress_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    close_result_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    closed_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    transcript_channel_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    transcript_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dm_channel_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    dm_message_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)


EXPECTED_SCHEMA: dict[str, tuple[str, ...]] = {
    "guilds": ("id",),
    "counters": ("key", "value"),
    "tickets": (
        "id",
        "guild_id",
        "number",
        "type",
        "creator_id",
        "channel_id",
        "state",
        "action_message_id",
        "close_confirm_message_id",
        "close_notice_message_id",
        "close_progress_message_id",
        "close_result_message_id",
        "closed_message_id",
        "transcript_channel_id",
        "transcript_message_id",
        "dm_channel_id",
        "dm_message_id",
        "created_at",
    ),
}
OPTIONAL_TABLES = {"alembic_version"}


@dataclass(slots=True, frozen=True)
class SchemaCheckResult:
    valid: bool
    reason: str | None = None
    backup_path: Path | None = None


def _ensure_sqlite_path(database_url: str) -> None:
    url = make_url(database_url)
    if not url.drivername.startswith("sqlite") or not url.database:
        return
    path = Path(url.database)
    if path.parent and path.parent != Path("."):
        path.parent.mkdir(parents=True, exist_ok=True)


def _normalize_async_database_url(database_url: str) -> str:
    if database_url.startswith("sqlite+aiosqlite://"):
        return database_url
    if database_url.startswith("sqlite:///"):
        return database_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if database_url.startswith("sqlite://"):
        return database_url.replace("sqlite://", "sqlite+aiosqlite://", 1)
    return database_url


def build_engine(database_url: str) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    _ensure_sqlite_path(database_url)
    engine = create_async_engine(_normalize_async_database_url(database_url), future=True, pool_pre_ping=True)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


def sqlite_database_path(database_url: str) -> Path | None:
    url = make_url(database_url)
    if not url.drivername.startswith("sqlite") or not url.database:
        return None
    return Path(url.database)


def check_sqlite_schema(database_url: str) -> SchemaCheckResult:
    path = sqlite_database_path(database_url)
    if path is None or not path.exists():
        return SchemaCheckResult(valid=True)

    with sqlite3.connect(path) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        table_names = {row[0] for row in cursor.fetchall()}

        extras = table_names - set(EXPECTED_SCHEMA) - OPTIONAL_TABLES
        if extras:
            return SchemaCheckResult(
                valid=False,
                reason=f"Найдены лишние таблицы старой схемы: {', '.join(sorted(extras))}",
            )

        for table_name, expected_columns in EXPECTED_SCHEMA.items():
            if table_name not in table_names:
                continue
            cursor.execute(f"PRAGMA table_info({table_name})")
            actual_columns = tuple(row[1] for row in cursor.fetchall())
            if actual_columns != expected_columns:
                return SchemaCheckResult(
                    valid=False,
                    reason=(
                        f"Таблица {table_name} использует старую схему "
                        f"({', '.join(actual_columns)} -> ожидалось {', '.join(expected_columns)})"
                    ),
                )

    return SchemaCheckResult(valid=True)


def backup_and_recreate_sqlite(database_url: str) -> SchemaCheckResult:
    result = check_sqlite_schema(database_url)
    if result.valid:
        return result

    path = sqlite_database_path(database_url)
    if path is None or not path.exists():
        return result

    timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    backup_path = path.with_name(f"{path.name}.backup-{timestamp}")
    try:
        shutil.move(str(path), str(backup_path))
    except PermissionError as exc:  # pragma: no cover - Windows file lock edge case
        try:
            shutil.copy2(str(path), str(backup_path))
            with sqlite3.connect(path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
                table_names = [row[0] for row in cursor.fetchall()]
                for table_name in table_names:
                    cursor.execute(f'DROP TABLE IF EXISTS "{table_name}"')
                conn.commit()
        except Exception as fallback_exc:  # pragma: no cover - genuine external lock
            raise RuntimeError(
                "Файл базы данных занят другим процессом. Закройте просмотрщик SQLite или другой бот, затем запустите ещё раз."
            ) from fallback_exc
    return SchemaCheckResult(valid=True, reason=result.reason, backup_path=backup_path)
