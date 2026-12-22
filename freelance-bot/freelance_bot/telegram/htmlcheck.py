"""A strict check that a message is valid for Telegram's HTML parse mode.

Telegram rejects a message with a stray ``<`` or an unclosed tag ("can't parse entities").
The bot escapes everything, and this checker is the safety net used by the tests, the
self-test and the preview to prove it.
"""

from __future__ import annotations

import re

ALLOWED_TAGS = ("b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "code", "pre", "tg-spoiler", "blockquote", "a")
_TAG_RE = re.compile(
    r"<(?P<close>/)?(?P<name>[a-zA-Z][a-zA-Z0-9-]*)(?P<attrs>(?:\s+[a-zA-Z-]+(?:=\"[^\"<>]*\")?)*)\s*>"
)
_ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|#\d{1,7}|#x[0-9a-fA-F]{1,6});")
_ALLOWED_ATTRS = {"a": ("href",), "blockquote": ("expandable",), "code": ("class",), "pre": ()}


def telegram_html_problems(text: str) -> list[str]:
    """Return a list of problems (empty when the markup is fine)."""
    problems: list[str] = []
    stack: list[str] = []
    position = 0
    for match in _TAG_RE.finditer(text):
        problems += _plain_problems(text[position:match.start()])
        position = match.end()
        name = match.group("name").lower()
        if name not in ALLOWED_TAGS:
            problems.append(f"tag <{name}> is not supported")
            continue
        if match.group("close"):
            if not stack or stack[-1] != name:
                problems.append(f"</{name}> does not match the open tag")
            else:
                stack.pop()
            continue
        for attr in re.findall(r"\s+([a-zA-Z-]+)", match.group("attrs") or ""):
            if attr.lower() not in _ALLOWED_ATTRS.get(name, ()):
                problems.append(f"attribute {attr} is not allowed on <{name}>")
        if name in ("code", "pre") and "blockquote" in stack and name == "pre":
            problems.append("<pre> inside <blockquote>")
        if name in stack and name in ("a", "blockquote", "pre", "code"):
            problems.append(f"<{name}> is nested in itself")
        stack.append(name)
    problems += _plain_problems(text[position:])
    problems += [f"<{name}> is not closed" for name in stack]
    return problems


def _plain_problems(chunk: str) -> list[str]:
    out = []
    if "<" in chunk or ">" in chunk:
        out.append("unescaped < or > in the text")
    if "&" in _ENTITY_RE.sub("", chunk):
        out.append("unescaped & in the text")
    return out
