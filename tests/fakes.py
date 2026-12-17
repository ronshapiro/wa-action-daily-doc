"""Minimal in-memory fakes for testing `wa-action-daily-doc` against `whatsapp_core.api`."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TypeVar

from whatsapp_core.api import (
  AgyResult,
  AlertLevel,
  CalendarEventResult,
  ChatMessageRecord,
  ChatReactionRecord,
  Defaults,
  GmailSendResult,
  GogError,
  HomeAssistantState,
  SqlValue,
)

_T = TypeVar("_T")


class FakeStorage:
  """Minimal `PluginStorage` backed by a temp SQLite file."""

  def __init__(self, path: Path) -> None:
    self._connection = sqlite3.connect(path)

  async def execute(self, sql: str, parameters: tuple[SqlValue, ...] = ()) -> None:
    with self._connection:
      self._connection.execute(sql, parameters)

  async def execute_many(self, sql: str, parameter_rows: list[tuple[SqlValue, ...]]) -> None:
    with self._connection:
      self._connection.executemany(sql, parameter_rows)

  async def fetch_all(
    self, sql: str, parameters: tuple[SqlValue, ...] = ()
  ) -> list[tuple[SqlValue, ...]]:
    cursor = self._connection.execute(sql, parameters)
    return list(cursor.fetchall())

  def close(self) -> None:
    self._connection.close()


@dataclass
class FakeAppView:
  defaults: Defaults = field(default_factory=Defaults)
  accounts: set[str] = field(default_factory=lambda: {"primary", "rondo_prepaid"})
  has_home_assistant: bool = False

  def has_account(self, name: str) -> bool:
    return name in self.accounts


class FakeWhatsApp:
  def __init__(self) -> None:
    self.sent: list[tuple[str | None, str, str]] = []
    self.fail_with: str | None = None

  async def send_text(self, account: str | None, jid: str, text: str) -> None:
    if self.fail_with is not None:
      raise RuntimeError(self.fail_with)
    self.sent.append((account, jid, text))

  async def send_image(
    self, account: str | None, jid: str, image: bytes, caption: str = ""
  ) -> None:
    return None

  async def send_video(
    self, account: str | None, jid: str, video: bytes, caption: str = ""
  ) -> None:
    return None

  async def send_audio(
    self, account: str | None, jid: str, audio: bytes, ptt: bool = False
  ) -> None:
    return None

  async def send_document(
    self,
    account: str | None,
    jid: str,
    document: bytes,
    caption: str = "",
    file_name: str = "",
    mime_type: str = "",
  ) -> None:
    return None

  async def send_reaction(
    self, account: str | None, jid: str, message_id: str, sender_jid: str, emoji: str
  ) -> None:
    return None

  def send_text_from_thread(
    self,
    account: str | None,
    jid: str,
    text: str,
    timeout: timedelta = timedelta(seconds=30),
  ) -> None:
    return None


class FakeGog:
  def __init__(self, doc_text: str = "") -> None:
    self.doc_text = doc_text
    self.calls: list[tuple[str, tuple[object, ...]]] = []
    self.fail_methods: dict[str, str] = {}

  def _maybe_fail(self, method: str) -> None:
    if method in self.fail_methods:
      raise GogError(self.fail_methods[method])

  async def gmail_send(
    self,
    *,
    account: str,
    to: str,
    subject: str,
    html_body: str,
    attachments: Sequence[str] = (),
    bcc: str = "",
  ) -> GmailSendResult:
    raise NotImplementedError

  async def gmail_reply(
    self,
    *,
    account: str,
    parent_message_id: str,
    to: str,
    html_body: str,
    attachments: Sequence[str] = (),
    bcc: str = "",
  ) -> GmailSendResult:
    raise NotImplementedError

  async def docs_cat(self, *, account: str, doc_id: str, tab: str = "") -> str:
    self.calls.append(("docs_cat", (account, doc_id, tab)))
    self._maybe_fail("docs_cat")
    return self.doc_text

  async def docs_clear(self, *, account: str, doc_id: str, tab: str = "") -> None:
    self.calls.append(("docs_clear", (account, doc_id, tab)))
    self._maybe_fail("docs_clear")

  async def docs_write(self, *, account: str, doc_id: str, text: str, tab: str = "") -> None:
    raise NotImplementedError

  async def clear_and_set_text(
    self, *, account: str, doc_id: str, text: str, tab: str = ""
  ) -> None:
    self.calls.append(("clear_and_set_text", (account, doc_id, text, tab)))
    self._maybe_fail("clear_and_set_text")
    self.doc_text = text

  async def docs_raw(self, *, account: str, doc_id: str, tab: str) -> str:
    raise NotImplementedError

  async def docs_insert(
    self, *, account: str, doc_id: str, text: str, tab: str, index: int
  ) -> None:
    raise NotImplementedError

  async def docs_insert_table(
    self,
    *,
    account: str,
    doc_id: str,
    tab: str,
    index: int,
    values: Sequence[Sequence[str]],
  ) -> None:
    raise NotImplementedError

  async def docs_insert_image(
    self, *, account: str, doc_id: str, tab: str, file_path: str, at: str
  ) -> None:
    raise NotImplementedError

  async def docs_delete_text(self, *, account: str, doc_id: str, tab: str, at: str) -> None:
    raise NotImplementedError

  async def docs_delete_range(
    self, *, account: str, doc_id: str, tab: str, start: int, end: int
  ) -> None:
    raise NotImplementedError

  async def docs_format(
    self,
    *,
    account: str,
    doc_id: str,
    tab: str,
    match: str,
    named_style: str,
    match_all: bool = False,
    font_size: int | None = None,
    text_color: str = "",
  ) -> None:
    raise NotImplementedError

  async def sheets_get(
    self, *, account: str, spreadsheet_id: str, range_name: str
  ) -> list[list[str]]:
    raise NotImplementedError

  async def sheets_clear(self, *, account: str, spreadsheet_id: str, range_name: str) -> None:
    raise NotImplementedError

  async def sheets_update(
    self,
    *,
    account: str,
    spreadsheet_id: str,
    range_name: str,
    values: Sequence[Sequence[str]],
  ) -> None:
    raise NotImplementedError

  async def calendar_create(
    self,
    *,
    account: str,
    calendar_id: str,
    summary: str,
    start: datetime,
    end: datetime,
    description: str = "",
    location: str = "",
    reminders: Sequence[str] = (),
  ) -> CalendarEventResult:
    raise NotImplementedError


class FakeAgy:
  async def run(
    self,
    task_name: str,
    group_name: str,
    prompt: str,
    timeout: float,
    effort: str = "",
    model: str = "",
  ) -> AgyResult:
    raise NotImplementedError


class FakeAlerts:
  def __init__(self) -> None:
    self.reports: list[tuple[str, str, str, str]] = []

  def report(self, level: AlertLevel, source: str, context: str, message: str) -> None:
    self.reports.append((level.value, source, context, message))


class FakeMessageHistory:
  def __init__(
    self,
    recorded_messages: Sequence[ChatMessageRecord] = (),
    recorded_reactions: Sequence[ChatReactionRecord] = (),
    identifiers_by_account: dict[str, Sequence[str]] | None = None,
  ) -> None:
    self.recorded_messages = list(recorded_messages)
    self.recorded_reactions = list(recorded_reactions)
    self.identifiers_by_account = identifiers_by_account or {}

  async def get_latest_message_from_senders(
    self, chat_jid: str, sender_identifiers: Sequence[str], since: datetime
  ) -> ChatMessageRecord | None:
    matches = [
      msg
      for msg in self.recorded_messages
      if msg.chat_jid == chat_jid
      and msg.created_at >= since
      and msg.sender_jid in sender_identifiers
    ]
    return max(matches, key=lambda msg: msg.created_at) if matches else None

  async def get_messages_since(self, chat_jid: str, since: datetime) -> list[ChatMessageRecord]:
    return [
      msg for msg in self.recorded_messages if msg.chat_jid == chat_jid and msg.created_at >= since
    ]

  async def get_reactions_for_message(
    self, chat_jid: str, target_message_id: str
  ) -> list[ChatReactionRecord]:
    return [
      reaction
      for reaction in self.recorded_reactions
      if reaction.chat_jid == chat_jid and reaction.target_message_id == target_message_id
    ]

  async def account_identifiers(self, account: str | None) -> list[str]:
    if account is None:
      return []
    return list(self.identifiers_by_account.get(account, ()))

  async def canonical_sender_id(self, sender_jid: str) -> str:
    return sender_jid


class FakeHomeAssistant:
  async def get_state(self, entity_id: str) -> HomeAssistantState:
    raise NotImplementedError

  async def call_service(
    self,
    domain: str,
    service: str,
    data: Mapping[str, object] | None = None,
  ) -> None:
    raise NotImplementedError


class FakeContext:
  def __init__(
    self,
    storage: FakeStorage,
    *,
    now: Callable[[], datetime] | None = None,
    messages: FakeMessageHistory | None = None,
  ) -> None:
    self.storage = storage
    self.whatsapp = FakeWhatsApp()
    self.gog = FakeGog()
    self.agy = FakeAgy()
    self.alerts = FakeAlerts()
    self.messages = messages or FakeMessageHistory()
    self.home_assistant = FakeHomeAssistant()
    self.now = now or (lambda: datetime(2026, 11, 3, 13, 0, tzinfo=UTC))
    self.log = logging.getLogger("wa_action_daily_doc.test")
    self.defaults = Defaults(google_account="shapiro.rd@gmail.com")

  async def run_blocking(self, function: Callable[..., _T], /, *args: object) -> _T:
    return await asyncio.to_thread(function, *args)
