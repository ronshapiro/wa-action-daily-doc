"""Config model of the `daily_emoji_count_doc` action."""

from datetime import time
from typing import Self

from whatsapp_core.api import ActionConfig, Defaults


def extract_doc_id(raw: str) -> str:
  """Extract a Google Doc ID from either a full docs.google.com URL or a bare ID."""
  trimmed = raw.strip()
  marker = "/document/d/"
  if marker in trimmed:
    _, _, remainder = trimmed.partition(marker)
    document_id, _, _ = remainder.partition("/")
    return document_id.strip()
  return trimmed


def _parse_clock_time(raw: str, field_name: str) -> time:
  """Parse a single "HH:MM" time string. Raises ValueError when missing or malformed."""
  text = raw.strip()
  parts = text.split(":")
  if len(parts) == 2 and all(part.isascii() and part.isdigit() for part in parts):
    hour, minute = int(parts[0]), int(parts[1])
    if hour < 24 and minute < 60 and len(parts[1]) == 2:
      return time(hour, minute)
  raise ValueError(f"invalid {field_name} {text!r}: expected HH:MM format")


def parse_schedule_time(raw: str) -> time:
  """Parse a single "HH:MM" schedule time string. Raises ValueError when missing or malformed."""
  return _parse_clock_time(raw, "schedule_time")


def parse_time_range(raw: str) -> tuple[time, time]:
  """Parse a single "HH:MM-HH:MM" time range string. Raises ValueError when malformed."""
  text = raw.strip()
  parts = text.split("-")
  if len(parts) != 2:
    raise ValueError(f"invalid time_range {text!r}: expected HH:MM-HH:MM format")
  start_text, end_text = parts[0].strip(), parts[1].strip()
  try:
    start_time = _parse_clock_time(start_text, "time_range")
    end_time = _parse_clock_time(end_text, "time_range")
  except ValueError as error:
    raise ValueError(f"invalid time_range {text!r}: expected HH:MM-HH:MM format") from error
  if start_time >= end_time:
    raise ValueError(f"invalid time_range {text!r}: start time must be before end time")
  return (start_time, end_time)


class DailyEmojiCountConfig(ActionConfig):
  whatsapp_account: str = ""
  google_account: str = ""
  doc_id: str = ""
  schedule_time: str | list[str] = ""
  time_range: str | list[str] = ""

  def with_defaults(self, defaults: Defaults) -> Self:
    return self.model_copy(
      update={"google_account": self.google_account or defaults.google_account}
    )

  def get_doc_id(self) -> str:
    return extract_doc_id(self.doc_id)

  def raw_schedule_times(self) -> list[str]:
    """Return the configured schedule time strings without parsing."""
    if isinstance(self.schedule_time, list):
      return list(self.schedule_time)
    text = self.schedule_time.strip()
    return [text] if text else []

  def get_schedule_times(self) -> list[time]:
    """Parse `schedule_time` ("HH:MM" or list). Raises ValueError when missing or malformed."""
    raw_entries = self.raw_schedule_times()
    if not raw_entries:
      raise ValueError("missing schedule_time")
    parsed = [parse_schedule_time(entry) for entry in raw_entries]
    return list(dict.fromkeys(parsed))

  def get_schedule_time(self) -> time:
    """Return the first parsed schedule time."""
    return self.get_schedule_times()[0]

  def raw_time_ranges(self) -> list[str]:
    """Return the configured time range strings without parsing."""
    if isinstance(self.time_range, list):
      return list(self.time_range)
    text = self.time_range.strip()
    return [text] if text else []

  def get_time_ranges(self) -> list[tuple[time, time]]:
    """Parse `time_range` ("HH:MM-HH:MM" or list). Returns empty list when omitted."""
    raw_entries = self.raw_time_ranges()
    if not raw_entries:
      return []
    parsed = [parse_time_range(entry) for entry in raw_entries]
    return list(dict.fromkeys(parsed))
