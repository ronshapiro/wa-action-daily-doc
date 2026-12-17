"""Config model of the `daily_doc_message` action."""

from datetime import time
from typing import Self

from whatsapp_core.api import ActionConfig, Defaults


class DailyDocMessageConfig(ActionConfig):
  whatsapp_account: str = ""
  google_account: str = ""
  doc_id: str = ""
  schedule_time: str = ""

  def with_defaults(self, defaults: Defaults) -> Self:
    return self.model_copy(
      update={"google_account": self.google_account or defaults.google_account}
    )

  def get_schedule_time(self) -> time:
    """Parse `schedule_time` ("HH:MM"). Raises ValueError when missing or malformed."""
    text = self.schedule_time.strip()
    if not text:
      raise ValueError("missing schedule_time")
    parts = text.split(":")
    if len(parts) == 2 and all(part.isascii() and part.isdigit() for part in parts):
      hour, minute = int(parts[0]), int(parts[1])
      if hour < 24 and minute < 60 and len(parts[1]) == 2:
        return time(hour, minute)
    raise ValueError(f"invalid schedule_time {text!r}: expected HH:MM format")
