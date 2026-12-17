"""The `daily_doc_message` action: once a day, send a Google Doc's text to the rule's group.

Port of `dailydoc.go`. At `schedule_time` the action reads the doc; if it has any
non-whitespace text, it sends that text to the rule's `group_jid` and then clears the doc.
The doc is cleared only after a successful send, so a failed send is retried the next day
with nothing lost. Schedule-only: it never handles incoming messages.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from whatsapp_core.api import (
  Action,
  ActionContext,
  AlertLevel,
  AppConfigView,
  DailySchedule,
  MessagePreview,
  RunLocks,
  is_placeholder,
  is_valid_email_address,
)

from wa_action_daily_doc.daily_doc.config import DailyDocMessageConfig

DAILY_DOC_TIMEOUT = timedelta(minutes=2)

# Go held one mutex across all daily-doc runs; keep that so two rules never interleave.
_run_locks = RunLocks()


class DailyDocError(RuntimeError):
  """One daily-doc run failed; the message says which step."""


class DailyDocMessageAction(Action):
  type_name = "daily_doc_message"
  aliases = ("daily_doc_whatsapp",)
  Config = DailyDocMessageConfig

  config: DailyDocMessageConfig

  def validate(self, app: AppConfigView) -> list[str]:
    errors: list[str] = []
    if not self.config.doc_id.strip():
      errors.append(f"action {self.type_name!r} requires 'doc_id'")
    if not self.config.schedule_time.strip():
      errors.append(f"action {self.type_name!r} requires 'schedule_time'")
    elif not is_placeholder(self.config.schedule_time):
      try:
        self.config.get_schedule_time()
      except ValueError as error:
        errors.append(str(error))
    if self.config.google_account and not is_valid_email_address(self.config.google_account):
      errors.append(f"invalid google_account {self.config.google_account!r}")
    account = self.config.whatsapp_account.strip()
    if account and not app.has_account(account):
      errors.append(f"whatsapp account {account!r} not found in configured accounts")
    return errors

  def wants_message(self, message: MessagePreview) -> bool:
    return False

  def batch_key(self) -> str:
    return self.config.doc_id

  def schedules(self) -> list[DailySchedule]:
    name = f"daily-doc {self.config.doc_id.strip()}"
    return [DailySchedule(name, self.config.get_schedule_time(), self.run_scheduled)]

  async def run_scheduled(self, ctx: ActionContext) -> None:
    """The scheduled job: run once, turning a failure into an ERROR alert."""
    try:
      async with asyncio.timeout(DAILY_DOC_TIMEOUT.total_seconds()):
        await self.send_doc(ctx)
    except (DailyDocError, TimeoutError) as error:
      message = str(error) or f"timed out after {DAILY_DOC_TIMEOUT}"
      ctx.log.error("[DailyDoc Error] %s", message)
      ctx.alerts.report(
        AlertLevel.ERROR, "DailyDoc", self.rule.group_jid, f"Execution failed: {message}"
      )

  async def send_doc(self, ctx: ActionContext) -> None:
    """Read the doc, send it if non-blank, then clear it. Raises `DailyDocError`."""
    async with _run_locks:
      doc_id = self.config.doc_id.strip()
      account = self.config.google_account
      try:
        content = await ctx.gog.docs_cat(account=account, doc_id=doc_id)
      except Exception as error:
        raise DailyDocError(f"failed to read doc {doc_id}: {error}") from error

      if not content.strip():
        ctx.log.info("[DailyDoc] Doc %s contains no non-whitespace text; skipping.", doc_id)
        return

      group_jid = self.rule.group_jid.strip()
      if not group_jid:
        raise DailyDocError("failed to resolve target group for rule: rule missing group_jid")
      text = content.rstrip("\r\n")
      whatsapp_account = self.config.whatsapp_account.strip() or None
      ctx.log.info(
        "[DailyDoc] Sending message to %s via account %r: %r",
        group_jid,
        whatsapp_account or "primary",
        text,
      )
      try:
        await ctx.whatsapp.send_text(whatsapp_account, group_jid, text)
      except Exception as error:
        raise DailyDocError(f"failed to send WhatsApp message to {group_jid}: {error}") from error

      ctx.log.info("[DailyDoc] Message sent successfully. Clearing doc %s...", doc_id)
      try:
        await ctx.gog.docs_clear(account=account, doc_id=doc_id)
      except Exception as error:
        raise DailyDocError(
          f"message sent to {group_jid}, but failed to clear doc {doc_id}: {error}"
        ) from error
      ctx.log.info(
        "[DailyDoc] Successfully sent message to %s and cleared doc %s.", group_jid, doc_id
      )
