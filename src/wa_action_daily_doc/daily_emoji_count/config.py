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


def parse_schedule_time(raw: str) -> time:
  """Parse a single "HH:MM" time string. Raises ValueError when missing or malformed."""
  text = raw.strip()
  parts = text.split(":")
  if len(parts) == 2 and all(part.isascii() and part.isdigit() for part in parts):
    hour, minute = int(parts[0]), int(parts[1])
    if hour < 24 and minute < 60 and len(parts[1]) == 2:
      return time(hour, minute)
  raise ValueError(f"invalid schedule_time {text!r}: expected HH:MM format")


class DailyEmojiCountConfig(ActionConfig):
  whatsapp_account: str = ""
  google_account: str = ""
  doc_id: str = ""
  schedule_time: str | list[str] = ""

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
