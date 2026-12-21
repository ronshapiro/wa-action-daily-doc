"""Unit tests for `daily_emoji_count_doc` and emoji detection."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from whatsapp_core.api import ChatMessageRecord, ChatReactionRecord, Defaults, RuleInfo

from fakes import FakeAppView, FakeContext, FakeMessageHistory, FakeStorage
from wa_action_daily_doc.daily_emoji_count import DailyEmojiCountAction
from wa_action_daily_doc.daily_emoji_count.action import DailyEmojiCountError
from wa_action_daily_doc.daily_emoji_count.config import (
  DailyEmojiCountConfig,
  extract_doc_id,
  parse_time_range,
)
from wa_action_daily_doc.daily_emoji_count.emoji import contains_emoji

DOC_ID = "1202BNgZEvIzVu6vCCxrE2a4mctDIsK9vdrZp3f76YSc"
DOC_URL = f"https://docs.google.com/document/d/{DOC_ID}/edit?tab=t.0"
GROUP = "972524000555-1618738232@g.us"
JERUSALEM = ZoneInfo("Asia/Jerusalem")


@pytest.fixture
async def ctx(tmp_path: Path) -> AsyncIterator[FakeContext]:
  storage = FakeStorage(tmp_path / "app.db")
  yield FakeContext(
    storage=storage,
    now=lambda: datetime(2026, 11, 3, 13, 0, tzinfo=JERUSALEM),
  )
  storage.close()


def make_action(group_jid: str = GROUP, **options: object) -> DailyEmojiCountAction:
  data = {
    "whatsapp_account": "rondo_prepaid",
    "doc_id": DOC_URL,
    "schedule_time": "13:00",
    **options,
  }
  config = DailyEmojiCountConfig.model_validate(data).with_defaults(
    Defaults(google_account="shapiro.rd@gmail.com")
  )
  return DailyEmojiCountAction(config, RuleInfo(group_jid, 1))


@pytest.mark.parametrize(
  ("text", "expected"),
  [
    ("👍", True),
    ("מנחה היום - סמנו 👍 להגיע", True),
    ("שלום חברים מנחה ב-13:45", False),
    ("Hello everyone, are you coming?", False),
    ("12:30 - 13:45! Room #28.", False),
    ("תודה רבה ❤️", True),
    ("בעזרת ה' 🙏", True),
    ("אני 🙋‍♂️", True),
    ("🔥", True),
    ("כדורגל ⚽", True),
    ("1️⃣", True),
    ("", False),
    ("   \t\n  ", False),
  ],
)
def test_contains_emoji(text: str, expected: bool):
  assert contains_emoji(text) is expected


@pytest.mark.parametrize(
  ("raw", "expected"),
  [
    (DOC_URL, DOC_ID),
    (f"  https://docs.google.com/document/d/{DOC_ID}/edit  ", DOC_ID),
    (f"  {DOC_ID}  ", DOC_ID),
    ("", ""),
  ],
)
def test_extract_doc_id(raw: str, expected: str):
  assert extract_doc_id(raw) == expected


@pytest.mark.parametrize(
  ("text", "expected"),
  [("13:00", time(13, 0)), ("0:05", time(0, 5)), (" 23:59 ", time(23, 59))],
)
def test_get_schedule_time(text: str, expected: time):
  assert DailyEmojiCountConfig(schedule_time=text).get_schedule_time() == expected


@pytest.mark.parametrize("text", ["", "24:00", "13:60", "13:5", "1300", "aa:bb", "13:00:00"])
def test_get_schedule_time_invalid(text: str):
  with pytest.raises(ValueError):
    DailyEmojiCountConfig(schedule_time=text).get_schedule_time()


def test_validate_config():
  app = FakeAppView()
  assert make_action().validate(app) == []
  assert make_action(doc_id="").validate(app) == [
    "action 'daily_emoji_count_doc' requires 'doc_id'"
  ]
  assert make_action(schedule_time="").validate(app) == [
    "action 'daily_emoji_count_doc' requires 'schedule_time'"
  ]


async def test_sync_counts_unique_participants_and_excludes_prompt_sender(ctx: FakeContext):
  prompt_time = datetime(2026, 11, 3, 11, 30, tzinfo=JERUSALEM)
  ctx.messages = FakeMessageHistory(
    recorded_messages=[
      ChatMessageRecord(
        GROUP,
        "early_msg",
        "972508888888@s.whatsapp.net",
        "בוקר טוב ☀️",
        prompt_time - timedelta(hours=1),
      ),
      ChatMessageRecord(
        GROUP, "prompt_msg_123", "972549148935@s.whatsapp.net", "סמנו 👍", prompt_time
      ),
      ChatMessageRecord(
        GROUP,
        "msg_user1",
        "972501111111@s.whatsapp.net",
        "בדרך 🔥",
        prompt_time + timedelta(minutes=2),
      ),
      ChatMessageRecord(
        GROUP,
        "msg_user2",
        "972502222222@s.whatsapp.net",
        "מגיע 🙋‍♂️",
        prompt_time + timedelta(minutes=3),
      ),
      ChatMessageRecord(
        GROUP,
        "msg_user3",
        "972503333333@s.whatsapp.net",
        "מגיע גם",
        prompt_time + timedelta(minutes=4),
      ),
    ],
    recorded_reactions=[
      ChatReactionRecord(
        GROUP,
        "prompt_msg_123",
        "972501111111@s.whatsapp.net",
        "👍",
        prompt_time + timedelta(minutes=1),
      ),
      ChatReactionRecord(
        GROUP,
        "prompt_msg_123",
        "972509999999@s.whatsapp.net",
        "👍",
        prompt_time + timedelta(minutes=7),
      ),
      ChatReactionRecord(
        GROUP,
        "prompt_msg_123",
        "972549148935@s.whatsapp.net",
        "👍",
        prompt_time + timedelta(minutes=8),
      ),
    ],
    identifiers_by_account={"rondo_prepaid": ["972549148935@s.whatsapp.net"]},
  )

  count = await make_action().sync_emoji_count(ctx)
  assert count == 3
  assert ctx.gog.calls == [
    ("clear_and_set_text", ("shapiro.rd@gmail.com", DOC_ID, "3", "")),
  ]


async def test_primary_is_excluded_when_configured_as_prompt_account(ctx: FakeContext):
  prompt_time = datetime(2026, 11, 3, 11, 30, tzinfo=JERUSALEM)
  ctx.messages = FakeMessageHistory(
    recorded_messages=[
      ChatMessageRecord(
        GROUP, "prompt_primary", "972509999999@s.whatsapp.net", "סמנו 👍", prompt_time
      ),
    ],
    recorded_reactions=[
      ChatReactionRecord(
        GROUP,
        "prompt_primary",
        "972509999999@s.whatsapp.net",
        "👍",
        prompt_time + timedelta(minutes=1),
      ),
      ChatReactionRecord(
        GROUP,
        "prompt_primary",
        "972501111111@s.whatsapp.net",
        "👍",
        prompt_time + timedelta(minutes=2),
      ),
    ],
    identifiers_by_account={"primary": ["972509999999@s.whatsapp.net"]},
  )

  count = await make_action(whatsapp_account="primary").sync_emoji_count(ctx)
  assert count == 1
  assert ctx.gog.doc_text == "1"


async def test_no_prompt_message_today_writes_zero(ctx: FakeContext):
  yesterday = datetime(2026, 11, 2, 11, 30, tzinfo=JERUSALEM)
  ctx.messages = FakeMessageHistory(
    recorded_messages=[
      ChatMessageRecord(GROUP, "old_prompt", "rondo_prepaid", "סמנו 👍", yesterday)
    ],
    recorded_reactions=[
      ChatReactionRecord(GROUP, "old_prompt", "972501111111@s.whatsapp.net", "👍", yesterday)
    ],
    identifiers_by_account={"rondo_prepaid": ["rondo_prepaid"]},
  )

  count = await make_action().sync_emoji_count(ctx)
  assert count == 0
  assert ctx.gog.calls == [
    ("clear_and_set_text", ("shapiro.rd@gmail.com", DOC_ID, "0", "")),
  ]


async def test_clear_and_set_text_failure_is_reported(ctx: FakeContext):
  ctx.gog.fail_methods = {"clear_and_set_text": "permission denied"}
  with pytest.raises(
    DailyEmojiCountError,
    match=f"failed to update doc {DOC_ID} with count 0: permission denied",
  ):
    await make_action().sync_emoji_count(ctx)
  assert [name for name, _ in ctx.gog.calls] == ["clear_and_set_text"]


async def test_missing_group_jid_or_doc_id(ctx: FakeContext):
  with pytest.raises(DailyEmojiCountError, match="rule missing group_jid"):
    await make_action(group_jid="").sync_emoji_count(ctx)
  with pytest.raises(DailyEmojiCountError, match="rule missing doc_id"):
    await make_action(doc_id="").sync_emoji_count(ctx)


async def test_scheduled_run_turns_failures_into_alerts(ctx: FakeContext):
  ctx.gog.fail_methods = {"clear_and_set_text": "network error"}
  [schedule] = make_action().schedules()
  assert schedule.at == time(13, 0)
  await schedule.job(ctx)
  assert ctx.alerts.reports == [
    (
      "error",
      "DailyEmojiCount",
      GROUP,
      f"Execution failed: failed to update doc {DOC_ID} with count 0: network error",
    )
  ]


async def test_concurrent_runs_are_serialized(ctx: FakeContext):
  active = 0
  most_active = 0
  original_clear_and_set_text = ctx.gog.clear_and_set_text

  async def slow_clear_and_set_text(**arguments: str) -> None:
    nonlocal active, most_active
    active += 1
    most_active = max(most_active, active)
    await asyncio.sleep(0.02)
    active -= 1
    await original_clear_and_set_text(**arguments)

  ctx.gog.clear_and_set_text = slow_clear_and_set_text  # type: ignore[method-assign]
  await asyncio.gather(*(make_action().sync_emoji_count(ctx) for _ in range(3)))
  assert most_active == 1


def test_daily_emoji_count_schedules_multiple_times():
  action = DailyEmojiCountAction(
    DailyEmojiCountConfig(
      doc_id=DOC_ID,
      schedule_time=["13:00", "13:05", "16:00", "13:00"],
    ),
    RuleInfo(group_jid=GROUP, index=1),
  )
  schedules = action.schedules()
  assert [(schedule.name, schedule.at) for schedule in schedules] == [
    (f"daily-emoji-count {DOC_ID} 13:00", time(13, 0)),
    (f"daily-emoji-count {DOC_ID} 13:05", time(13, 5)),
    (f"daily-emoji-count {DOC_ID} 16:00", time(16, 0)),
  ]


@pytest.mark.parametrize(
  ("raw", "expected"),
  [
    ("13:00-13:45", (time(13, 0), time(13, 45))),
    (" 9:05 - 10:30 ", (time(9, 5), time(10, 30))),
    ("00:00-23:59", (time(0, 0), time(23, 59))),
  ],
)
def test_parse_time_range(raw: str, expected: tuple[time, time]):
  assert parse_time_range(raw) == expected


@pytest.mark.parametrize(
  "raw",
  [
    "",
    "13:00",
    "13:00-13:30-14:00",
    "-13:00",
    "13:00-",
    "13:00-24:00",
    "13:60-14:00",
    "13:0-14:00",
    "aa:bb-cc:dd",
    "13:00-13:00",
    "14:00-13:00",
  ],
)
def test_parse_time_range_invalid(raw: str):
  with pytest.raises(ValueError):
    parse_time_range(raw)


def test_get_time_ranges_empty_and_deduplicated():
  assert DailyEmojiCountConfig(time_range="").get_time_ranges() == []
  assert DailyEmojiCountConfig(time_range=[]).get_time_ranges() == []
  assert DailyEmojiCountConfig(
    time_range=["13:00-13:45", "16:00-17:00", "13:00-13:45"]
  ).get_time_ranges() == [
    (time(13, 0), time(13, 45)),
    (time(16, 0), time(17, 0)),
  ]


def test_validate_time_range():
  app = FakeAppView()
  assert make_action(time_range="13:00-13:45").validate(app) == []
  assert make_action(time_range=["13:00-13:45", "16:00-17:00"]).validate(app) == []
  assert make_action(time_range="<time_range>").validate(app) == []
  assert make_action(time_range="14:00-13:00").validate(app) == [
    "invalid time_range '14:00-13:00': start time must be before end time"
  ]
  assert make_action(time_range=["13:00-13:45", "bad"]).validate(app) == [
    "invalid time_range 'bad': expected HH:MM-HH:MM format"
  ]


async def test_sync_filters_reactions_and_messages_to_single_time_range(ctx: FakeContext):
  prompt_time = datetime(2026, 11, 3, 11, 30, tzinfo=JERUSALEM)
  ctx.messages = FakeMessageHistory(
    recorded_messages=[
      ChatMessageRecord(GROUP, "prompt_msg", "972549148935@s.whatsapp.net", "סמנו 👍", prompt_time),
      ChatMessageRecord(
        GROUP,
        "before_range",
        "972501111111@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 12, 59, 59, tzinfo=JERUSALEM),
      ),
      ChatMessageRecord(
        GROUP,
        "at_start",
        "972502222222@s.whatsapp.net",
        "🔥",
        datetime(2026, 11, 3, 13, 0, 0, tzinfo=JERUSALEM),
      ),
      ChatMessageRecord(
        GROUP,
        "at_end",
        "972503333333@s.whatsapp.net",
        "🙏",
        datetime(2026, 11, 3, 13, 45, 0, tzinfo=JERUSALEM),
      ),
      ChatMessageRecord(
        GROUP,
        "after_range",
        "972504444444@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 13, 45, 1, tzinfo=JERUSALEM),
      ),
    ],
    recorded_reactions=[
      ChatReactionRecord(
        GROUP,
        "prompt_msg",
        "972505555555@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 11, 35, tzinfo=JERUSALEM),
      ),
      ChatReactionRecord(
        GROUP,
        "prompt_msg",
        "972506666666@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 13, 20, tzinfo=JERUSALEM),
      ),
      ChatReactionRecord(
        GROUP,
        "prompt_msg",
        "972507777777@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 13, 50, tzinfo=JERUSALEM),
      ),
    ],
    identifiers_by_account={"rondo_prepaid": ["972549148935@s.whatsapp.net"]},
  )

  count = await make_action(time_range="13:00-13:45").sync_emoji_count(ctx)
  assert count == 3
  assert ctx.gog.doc_text == "3"


async def test_sync_supports_multiple_time_ranges_in_local_timezone(ctx: FakeContext):
  # 2026-11-03 in Asia/Jerusalem is UTC+2 (IST).
  prompt_time = datetime(2026, 11, 3, 9, 30, tzinfo=UTC)  # 11:30 local
  ctx.messages = FakeMessageHistory(
    recorded_messages=[
      ChatMessageRecord(GROUP, "prompt_msg", "972549148935@s.whatsapp.net", "סמנו 👍", prompt_time),
      ChatMessageRecord(
        GROUP,
        "first_range_msg",
        "972501111111@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 11, 10, tzinfo=UTC),  # 13:10 local
      ),
      ChatMessageRecord(
        GROUP,
        "between_ranges_msg",
        "972502222222@s.whatsapp.net",
        "🔥",
        datetime(2026, 11, 3, 12, 30, tzinfo=UTC),  # 14:30 local
      ),
      ChatMessageRecord(
        GROUP,
        "second_range_msg",
        "972503333333@s.whatsapp.net",
        "🙏",
        datetime(2026, 11, 3, 14, 15, tzinfo=UTC),  # 16:15 local
      ),
      ChatMessageRecord(
        GROUP,
        "duplicate_across_ranges",
        "972501111111@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 14, 20, tzinfo=UTC),  # 16:20 local
      ),
      ChatMessageRecord(
        GROUP,
        "after_all_ranges_msg",
        "972504444444@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 15, 5, tzinfo=UTC),  # 17:05 local
      ),
    ],
    recorded_reactions=[
      ChatReactionRecord(
        GROUP,
        "prompt_msg",
        "972505555555@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 14, 30, tzinfo=UTC),  # 16:30 local
      ),
      ChatReactionRecord(
        GROUP,
        "prompt_msg",
        "972506666666@s.whatsapp.net",
        "👍",
        datetime(2026, 11, 3, 12, 0, tzinfo=UTC),  # 14:00 local
      ),
    ],
    identifiers_by_account={"rondo_prepaid": ["972549148935@s.whatsapp.net"]},
  )

  count = await make_action(time_range=["13:00-13:45", "16:00-17:00"]).sync_emoji_count(ctx)
  assert count == 3
  assert ctx.gog.doc_text == "3"
