"""The `daily_emoji_count_doc` action: sync daily unique emoji participant count to a Google Doc.

At `schedule_time`, finds the latest message sent today by the configured account in the rule's
group, counts unique participants who either reacted to that prompt message with an emoji or
sent a message containing an emoji at or after it (excluding the prompt-sending account, and
optionally restricted to `time_range`), clears the target Google Doc, and writes the count as
its only text.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta, tzinfo

from whatsapp_core.api import (
  Action,
  ActionContext,
  AlertLevel,
  AppConfigView,
  DailySchedule,
  MessagePreview,
  RunLocks,
  extract_digits,
  is_placeholder,
  is_valid_email_address,
  to_non_agent_device,
)

from wa_action_daily_doc.daily_emoji_count.config import (
  DailyEmojiCountConfig,
  parse_schedule_time,
  parse_time_range,
)
from wa_action_daily_doc.daily_emoji_count.emoji import contains_emoji

DAILY_EMOJI_COUNT_TIMEOUT = timedelta(minutes=2)

_run_locks = RunLocks()


class DailyEmojiCountError(RuntimeError):
  """One daily emoji count sync run failed; the message says which step."""


class DailyEmojiCountAction(Action):
  type_name = "daily_emoji_count_doc"
  Config = DailyEmojiCountConfig

  config: DailyEmojiCountConfig

  def validate(self, app: AppConfigView) -> list[str]:
    errors: list[str] = []
    if not self.config.get_doc_id():
      errors.append(f"action {self.type_name!r} requires 'doc_id'")
    raw_times = self.config.raw_schedule_times()
    if not raw_times:
      errors.append(f"action {self.type_name!r} requires 'schedule_time'")
    else:
      for raw_time in raw_times:
        if is_placeholder(raw_time):
          continue
        try:
          parse_schedule_time(raw_time)
        except ValueError as error:
          errors.append(str(error))
    for raw_range in self.config.raw_time_ranges():
      if is_placeholder(raw_range):
        continue
      try:
        parse_time_range(raw_range)
      except ValueError as error:
        errors.append(str(error))
    if self.config.google_account and not is_valid_email_address(self.config.google_account):
      errors.append(f"invalid google_account {self.config.google_account!r}")
    whatsapp_account = self.config.whatsapp_account.strip()
    if whatsapp_account and not app.has_account(whatsapp_account):
      errors.append(f"whatsapp account {whatsapp_account!r} not found in configured accounts")
    return errors

  def wants_message(self, message: MessagePreview) -> bool:
    return False

  def batch_key(self) -> str:
    return self.config.get_doc_id()

  def schedules(self) -> list[DailySchedule]:
    doc_id = self.config.get_doc_id()
    return [
      DailySchedule(
        f"daily-emoji-count {doc_id} {scheduled_at.strftime('%H:%M')}",
        scheduled_at,
        self.run_scheduled,
      )
      for scheduled_at in self.config.get_schedule_times()
    ]

  async def run_scheduled(self, context: ActionContext) -> None:
    """The scheduled job: run once, turning a failure into an ERROR alert."""
    try:
      async with asyncio.timeout(DAILY_EMOJI_COUNT_TIMEOUT.total_seconds()):
        await self.sync_emoji_count(context)
    except (DailyEmojiCountError, TimeoutError) as error:
      message = str(error) or f"timed out after {DAILY_EMOJI_COUNT_TIMEOUT}"
      context.log.error("[DailyEmojiCount Error] %s", message)
      context.alerts.report(
        AlertLevel.ERROR, "DailyEmojiCount", self.rule.group_jid, f"Execution failed: {message}"
      )

  async def sync_emoji_count(self, context: ActionContext) -> int:
    """Count unique emoji participants since today's prompt, clear doc, and write count."""
    async with _run_locks:
      doc_id = self.config.get_doc_id()
      if not doc_id:
        raise DailyEmojiCountError("rule missing doc_id")
      group_jid = to_non_agent_device(self.rule.group_jid.strip())
      if not group_jid:
        raise DailyEmojiCountError(
          "failed to resolve target group for rule: rule missing group_jid"
        )

      count = await self._count_unique_participants(context, group_jid)
      google_account = self.config.google_account
      count_text = str(count)

      context.log.info(
        "[DailyEmojiCount] Writing count %s to doc %s via account %r...",
        count_text,
        doc_id,
        google_account,
      )
      try:
        await context.gog.clear_and_set_text(account=google_account, doc_id=doc_id, text=count_text)
      except Exception as error:
        raise DailyEmojiCountError(
          f"failed to update doc {doc_id} with count {count_text}: {error}"
        ) from error

      context.log.info(
        "[DailyEmojiCount] Successfully wrote count %s to doc %s for group %s.",
        count_text,
        doc_id,
        group_jid,
      )
      return count

  async def _count_unique_participants(self, context: ActionContext, group_jid: str) -> int:
    now = context.now()
    start_of_today = datetime.combine(now.date(), time.min, tzinfo=now.tzinfo)
    whatsapp_account = self.config.whatsapp_account.strip() or None
    sender_identifiers = await context.messages.account_identifiers(whatsapp_account)

    prompt = await context.messages.get_latest_message_from_senders(
      group_jid, sender_identifiers, start_of_today
    )
    if prompt is None:
      context.log.info(
        "[DailyEmojiCount] No prompt message found for group %s today; recording 0", group_jid
      )
      return 0

    excluded = await _build_excluded_ids(context, [prompt.sender_jid, *sender_identifiers])
    time_ranges = self.config.get_time_ranges()
    unique_participants: set[str] = set()

    for reaction in await context.messages.get_reactions_for_message(group_jid, prompt.message_id):
      if not reaction.emoji.strip():
        continue
      if time_ranges and not _is_within_time_ranges(reaction.created_at, time_ranges, now.tzinfo):
        continue
      await _add_participant(context, reaction.sender_jid, excluded, unique_participants)

    for message in await context.messages.get_messages_since(group_jid, prompt.created_at):
      if message.message_id == prompt.message_id:
        continue
      if time_ranges and not _is_within_time_ranges(message.created_at, time_ranges, now.tzinfo):
        continue
      if not contains_emoji(message.text):
        continue
      await _add_participant(context, message.sender_jid, excluded, unique_participants)

    return len(unique_participants)


def _is_within_time_ranges(
  moment: datetime, time_ranges: list[tuple[time, time]], timezone: tzinfo | None
) -> bool:
  local_time = moment.astimezone(timezone).time() if timezone is not None else moment.time()
  return any(start_time <= local_time <= end_time for start_time, end_time in time_ranges)


async def _build_excluded_ids(context: ActionContext, raw_identifiers: list[str]) -> set[str]:
  excluded: set[str] = set()
  for identifier in raw_identifiers:
    trimmed = identifier.strip()
    if not trimmed:
      continue
    excluded.add(trimmed.casefold())
    if digits := extract_digits(trimmed):
      excluded.add(digits)
    if "@" in trimmed:
      canonical = await context.messages.canonical_sender_id(trimmed)
      if canonical:
        excluded.add(canonical.casefold())
  return excluded


async def _add_participant(
  context: ActionContext,
  sender_jid: str,
  excluded: set[str],
  participants: set[str],
) -> None:
  clean_sender = sender_jid.strip()
  if not clean_sender:
    return
  canonical = await context.messages.canonical_sender_id(clean_sender)
  if not canonical:
    return
  if canonical.casefold() in excluded or clean_sender.casefold() in excluded:
    return
  participants.add(canonical)
