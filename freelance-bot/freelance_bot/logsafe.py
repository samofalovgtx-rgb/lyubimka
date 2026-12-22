"""Logging that is safe for PUBLIC workflow logs.

Rules of this project: logs contain counts and source health only. Never tokens, chat ids,
message texts, earnings or job contents. On top of that, every line goes through a redactor
that masks known secret values and anything that looks like a bot token, in case a library
exception drags one in.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Iterable, TextIO

_BOT_TOKEN_RE = re.compile(r"\b\d{5,15}:[A-Za-z0-9_-]{30,}\b")
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{12,}")
_KEY_RE = re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{8,}")


def redact(text: object, secrets: Iterable[str] = ()) -> str:
    out = str(text)
    for value in sorted({s for s in secrets if s and len(s) >= 4}, key=len, reverse=True):
        out = out.replace(value, "***")
    out = _BOT_TOKEN_RE.sub("***", out)
    out = _BEARER_RE.sub(r"\1***", out)
    out = _KEY_RE.sub("***", out)
    return out


def gh_escape(text: str) -> str:
    """Escape a message for a GitHub Actions workflow command."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def gh_escape_property(text: str) -> str:
    return gh_escape(text).replace(":", "%3A").replace(",", "%2C")


def annotation(level: str, title: str, message: str, limit: int = 3000) -> str:
    """Build a ``::notice`` / ``::warning`` / ``::error`` line (one annotation)."""
    if level not in ("notice", "warning", "error"):
        level = "notice"
    if len(message) > limit:
        message = message[: limit - 14].rstrip() + " ...[cut]"
    return f"::{level} title={gh_escape_property(title[:120])}::{gh_escape(message)}"


def in_github() -> bool:
    return os.environ.get("GITHUB_ACTIONS", "").lower() == "true"


class SafeLog:
    def __init__(self, secrets: Iterable[str] = (), stream: TextIO | None = None, github: bool | None = None):
        self._secrets = [s for s in secrets if s]
        self._stream = stream
        self.github = in_github() if github is None else github
        self.lines: list[str] = []        # kept for tests

    def add_secret(self, value: object) -> None:
        """Register a runtime value (such as the owner's chat id) so it is masked in our lines.

        Deliberately no ``::add-mask::`` command here: that would mean printing the value.
        """
        text = str(value)
        if len(text) >= 4 and text not in self._secrets:
            self._secrets.append(text)

    def _emit(self, line: str) -> None:
        line = redact(line, self._secrets)
        self.lines.append(line)
        print(line, file=self._stream or sys.stdout, flush=True)

    def info(self, message: str) -> None:
        self._emit(message)

    def warn(self, message: str) -> None:
        self._emit(annotation("warning", "freelance-bot", redact(message, self._secrets)) if self.github else f"WARNING: {message}")

    def error(self, message: str) -> None:
        self._emit(annotation("error", "freelance-bot", redact(message, self._secrets)) if self.github else f"ERROR: {message}")

    def notice(self, message: str, title: str = "freelance-bot") -> None:
        self._emit(annotation("notice", title, redact(message, self._secrets)) if self.github else f"NOTE: {message}")


def write_summary(lines: Iterable[str], secrets: Iterable[str] = ()) -> bool:
    """Append lines to the GitHub job summary (counts only). Returns False outside Actions."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return False
    try:
        with open(path, "a", encoding="utf-8") as fh:
            for line in lines:
                fh.write(redact(line, secrets) + "\n")
    except OSError:
        return False
    return True
