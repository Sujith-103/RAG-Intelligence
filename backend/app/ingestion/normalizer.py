"""Text normalization utilities preparing extracted text for chunking."""

from __future__ import annotations

import re
import unicodedata

# Strip unsafe C0/C1 control characters while preserving tab (\x09) and newline (\x0a).
_DISALLOWED_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad]")
_HORIZONTAL_SPACE_RE = re.compile(r"[ \t\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000]+")
_EXCESS_BLANK_LINES_RE = re.compile(r"\n{3,}")


def normalize_text(text: str) -> str:
    """Normalize line endings, Unicode spacing, control chars, and blank lines."""
    if not text:
        return ""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = unicodedata.normalize("NFKC", cleaned)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    cleaned = _DISALLOWED_CONTROL_RE.sub("", cleaned)

    normalized_lines = [
        _HORIZONTAL_SPACE_RE.sub(" ", line).strip() for line in cleaned.split("\n")
    ]
    joined = "\n".join(normalized_lines)
    joined = _EXCESS_BLANK_LINES_RE.sub("\n\n", joined)
    return joined.strip()
