"""Emoji character detection for counting messages that include emojis."""

_EMOJI_RANGES: tuple[tuple[int, int], ...] = (
  (0x1F600, 0x1F64F),  # Emoticons
  (0x1F300, 0x1F5FF),  # Misc Symbols and Pictographs
  (0x1F680, 0x1F6FF),  # Transport and Map
  (0x1F700, 0x1F77F),  # Alchemical Symbols
  (0x1F780, 0x1F7FF),  # Geometric Shapes Extended
  (0x1F800, 0x1F8FF),  # Supplemental Arrows-C
  (0x1F900, 0x1F9FF),  # Supplemental Symbols and Pictographs
  (0x1FA00, 0x1FA6F),  # Chess Symbols
  (0x1FA70, 0x1FAFF),  # Symbols and Pictographs Extended-A
  (0x2600, 0x26FF),  # Miscellaneous Symbols
  (0x2700, 0x27BF),  # Dingbats
  (0x2300, 0x23FF),  # Miscellaneous Technical
  (0x1F1E6, 0x1F1FF),  # Regional Indicator Symbols (flags)
  (0x1F004, 0x1F0CF),  # Playing cards, Mahjong, Dominoes
  (0x2194, 0x2199),  # Arrows
  (0x21A9, 0x21AA),  # Arrows
  (0x2934, 0x2935),  # Arrows
  (0x2B05, 0x2B07),  # Arrows
  (0x3030, 0x303D),  # Wavy dash, etc.
)

_EMOJI_CODEPOINTS: frozenset[int] = frozenset(
  {
    0x2B50,  # Star
    0x2B55,  # Heavy large circle
    0x203C,  # Double exclamation mark
    0x2049,  # Exclamation question mark
    0x2122,  # Trade mark
    0x2139,  # Information
    0x3297,  # Circled ideograph congratulation
    0x3299,  # Circled ideograph secret
    0x20E3,  # Combining enclosing keycap (e.g. 1️⃣)
  }
)


def is_emoji_codepoint(character: str) -> bool:
  """Report whether a single Unicode character is considered an emoji."""
  if not character:
    return False
  codepoint = ord(character)
  if codepoint in _EMOJI_CODEPOINTS:
    return True
  return any(start <= codepoint <= end for start, end in _EMOJI_RANGES)


def contains_emoji(text: str) -> bool:
  """Return True if `text` contains at least one emoji character."""
  return any(is_emoji_codepoint(character) for character in text)
