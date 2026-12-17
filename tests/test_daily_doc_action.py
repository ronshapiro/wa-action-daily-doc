"""Unit tests for `daily_doc_message`."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import time
from pathlib import Path

import pytest
from whatsapp_core.api import Defaults, RuleInfo

from fakes import FakeAppView, FakeContext, FakeStorage
from wa_action_daily_doc.daily_doc import DailyDocMessageAction
from wa_action_daily_doc.daily_doc.action import DailyDocError
from wa_action_daily_doc.daily_doc.config import DailyDocMessageConfig

DOC_ID = "1BYbNlreWvH2zuz9kv0CcJg9rJNrKVN6barkWxnh38_k"
GROUP = "972524000555-1618738232@g.us"


@pytest.fixture
async def ctx(tmp_path: Path) -> AsyncIterator[FakeContext]:
  storage = FakeStorage(tmp_path / "app.db")
  yield FakeContext(storage=storage)
  storage.close()


def make_action(group_jid: str = GROUP, **options: object) -> DailyDocMessageAction:
  data = {
    "whatsapp_account": "rondo_prepaid",
    "doc_id": DOC_ID,
    "schedule_time": "11:30",
    **options,
  }
  config = DailyDocMessageConfig.model_validate(data).with_defaults(
    Defaults(google_account="shapiro.rd@gmail.com")
  )
  return DailyDocMessageAction(config, RuleInfo(group_jid, 1))


def test_validate_accepts_valid_config_and_rejects_invalid():
  app = FakeAppView()
  assert make_action().validate(app) == []
  assert make_action(doc_id="").validate(app) == ["action 'daily_doc_message' requires 'doc_id'"]
  assert make_action(schedule_time="").validate(app) == [
    "action 'daily_doc_message' requires 'schedule_time'"
  ]
  assert make_action(whatsapp_account="missing").validate(app) == [
    "whatsapp account 'missing' not found in configured accounts"
  ]


async def test_success_sends_then_clears(ctx: FakeContext):
  ctx.gog.doc_text = "*מנחה היום* - 28-2-Toy\n"
  await make_action().send_doc(ctx)
  assert ctx.whatsapp.sent == [("rondo_prepaid", GROUP, "*מנחה היום* - 28-2-Toy")]
  assert [name for name, _ in ctx.gog.calls] == ["docs_cat", "docs_clear"]
  assert ctx.gog.calls[1][1] == ("shapiro.rd@gmail.com", DOC_ID, "")


async def test_blank_account_sends_from_primary(ctx: FakeContext):
  ctx.gog.doc_text = "hello"
  await make_action(whatsapp_account="").send_doc(ctx)
  assert ctx.whatsapp.sent == [(None, GROUP, "hello")]


async def test_whitespace_only_sends_nothing_and_keeps_the_doc(ctx: FakeContext):
  ctx.gog.doc_text = "  \n\t\n"
  await make_action().send_doc(ctx)
  assert ctx.whatsapp.sent == []
  assert [name for name, _ in ctx.gog.calls] == ["docs_cat"]


async def test_send_failure_does_not_clear_the_doc(ctx: FakeContext):
  ctx.gog.doc_text = "hello"
  ctx.whatsapp.fail_with = "not connected"
  with pytest.raises(DailyDocError, match=f"failed to send WhatsApp message to {GROUP}"):
    await make_action().send_doc(ctx)
  assert [name for name, _ in ctx.gog.calls] == ["docs_cat"]


async def test_clear_failure_is_reported(ctx: FakeContext):
  ctx.gog.doc_text = "hello"
  ctx.gog.fail_methods = {"docs_clear": "permission denied"}
  with pytest.raises(DailyDocError, match="message sent to .*, but failed to clear doc"):
    await make_action().send_doc(ctx)
  assert len(ctx.whatsapp.sent) == 1


async def test_read_failure_is_reported(ctx: FakeContext):
  ctx.gog.fail_methods = {"docs_cat": "not found"}
  with pytest.raises(DailyDocError, match=f"failed to read doc {DOC_ID}: not found"):
    await make_action().send_doc(ctx)
  assert ctx.whatsapp.sent == []


async def test_missing_group_jid(ctx: FakeContext):
  ctx.gog.doc_text = "hello"
  with pytest.raises(DailyDocError, match="rule missing group_jid"):
    await make_action(group_jid="").send_doc(ctx)


async def test_scheduled_run_turns_failures_into_alerts(ctx: FakeContext):
  ctx.gog.fail_methods = {"docs_cat": "not found"}
  [schedule] = make_action().schedules()
  assert schedule.at == time(11, 30)
  await schedule.job(ctx)
  assert ctx.alerts.reports == [
    ("error", "DailyDoc", GROUP, f"Execution failed: failed to read doc {DOC_ID}: not found")
  ]


async def test_concurrent_runs_are_serialized(ctx: FakeContext):
  ctx.gog.doc_text = "hello"
  active = 0
  most_active = 0
  original_cat = ctx.gog.docs_cat

  async def slow_cat(**arguments: str) -> str:
    nonlocal active, most_active
    active += 1
    most_active = max(most_active, active)
    await asyncio.sleep(0.02)
    active -= 1
    return await original_cat(**arguments)

  ctx.gog.docs_cat = slow_cat  # type: ignore[method-assign]
  await asyncio.gather(*(make_action().send_doc(ctx) for _ in range(3)))
  assert most_active == 1
  assert len(ctx.whatsapp.sent) == 3


@pytest.mark.parametrize(
  ("text", "expected"),
  [("11:30", time(11, 30)), ("0:05", time(0, 5)), (" 23:59 ", time(23, 59))],
)
def test_get_schedule_time(text: str, expected: time):
  assert DailyDocMessageConfig(schedule_time=text).get_schedule_time() == expected


@pytest.mark.parametrize("text", ["", "24:00", "11:60", "11:5", "1130", "aa:bb", "11:30:00"])
def test_get_schedule_time_invalid(text: str):
  with pytest.raises(ValueError):
    DailyDocMessageConfig(schedule_time=text).get_schedule_time()
