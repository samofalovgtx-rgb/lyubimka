"""Text helpers: cleaning untrusted text, escaping for Telegram HTML, cutting, language guess."""

from __future__ import annotations

import html
import re
import unicodedata

_TAG_RE = re.compile(r"<[^>]*>")
_BLOCK_TAG_RE = re.compile(r"(?i)<\s*(?:br|/p|/div|/h[1-6]|/tr|/ul|/ol)\b[^>]*>")
_INLINE_TAG_RE = re.compile(
    r"(?i)<\s*/?\s*(?:b|i|u|s|em|strong|span|a|font|code|small|sub|sup|mark|ins|del)\b[^>]*>"
)
_LI_OPEN_RE = re.compile(r"(?i)<\s*li\b[^>]*>")
_SCRIPT_RE = re.compile(r"(?is)<\s*(script|style)\b.*?<\s*/\s*\1\s*>")
_COMMENT_RE = re.compile(r"(?s)<!--.*?-->")
_WS_RE = re.compile(r"[ \t\u00a0\u2000-\u200a\u202f\u205f\u3000]+")
_MANY_NL_RE = re.compile(r"\n{3,}")
# Zero-width and bidi control characters that can be used to disguise text.
_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_SENTENCE_END_RE = re.compile(r"[.!?…](?=\s|$)")


def strip_tags(raw: str | None) -> str:
    """Turn untrusted HTML (or plain text) into clean plain text.

    Tags are removed, entities are decoded, control characters are dropped.
    The result is NOT escaped: call :func:`esc` right before putting it in a message.
    """
    if not raw:
        return ""
    text = str(raw)
    text = _COMMENT_RE.sub(" ", text)
    text = _SCRIPT_RE.sub(" ", text)
    text = _BLOCK_TAG_RE.sub("\n", text)
    text = _LI_OPEN_RE.sub("\n• ", text)
    text = _INLINE_TAG_RE.sub("", text)      # <b>word</b>, -> word,   (no stray space)
    text = _TAG_RE.sub(" ", text)
    # Entities may be double-encoded in feeds ("&amp;lt;b&amp;gt;"): decode twice, then strip again.
    for _ in range(2):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = _TAG_RE.sub(" ", decoded)
    return clean_text(text)


def clean_text(text: str | None) -> str:
    """Normalise whitespace and remove control/invisible characters from plain text."""
    if not text:
        return ""
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    text = _INVISIBLE_RE.sub("", text)
    text = "".join(
        ch for ch in text if ch == "\n" or ch == "\t" or unicodedata.category(ch)[0] != "C"
    )
    text = _WS_RE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = _MANY_NL_RE.sub("\n\n", text)
    return text.strip()


def one_line(text: str | None) -> str:
    """Collapse any text into a single line."""
    return re.sub(r"\s+", " ", clean_text(text)).strip()


def esc(text: object) -> str:
    """Escape text for Telegram HTML parse mode (only &, < and > matter there)."""
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def esc_attr(text: object) -> str:
    """Escape text for an HTML attribute value."""
    return esc(text).replace('"', "&quot;")


def utf16_len(text: str) -> int:
    """Length in UTF-16 code units: this is how Telegram counts message length."""
    return len(text.encode("utf-16-le")) // 2


def truncate(text: str | None, limit: int, *, ellipsis: str = "…") -> str:
    """Cut text to ``limit`` characters, preferring a sentence end, then a word boundary."""
    text = (text or "").strip()
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit <= len(ellipsis):
        return text[:limit]
    window = text[: limit - len(ellipsis)]
    # 1) last sentence end in the second half of the window
    best = -1
    for match in _SENTENCE_END_RE.finditer(window):
        best = match.end()
    if best >= max(20, int(len(window) * 0.5)):
        return window[:best].rstrip()
    # 2) last whitespace
    cut = max(window.rfind(" "), window.rfind("\n"))
    if cut >= int(len(window) * 0.5):
        window = window[:cut]
    return window.rstrip(" ,;:-–—\n") + ellipsis


def summarize(text: str | None, max_chars: int = 320, max_lines: int = 3) -> str:
    """Short summary of a description: the first lines, cut at a sentence boundary."""
    text = clean_text(text)
    if not text:
        return ""
    lines = [ln for ln in text.split("\n") if ln.strip()]
    text = " ".join(lines[: max(1, max_lines * 2)])
    text = re.sub(r"\s+", " ", text)
    return truncate(text, max_chars)


# --- matching helpers -------------------------------------------------------------------------

_APOSTROPHES = str.maketrans({"’": "'", "ʼ": "'", "`": "'", "‘": "'", "ё": "е"})


def normalize_for_match(text: str | None) -> str:
    """Lower-case text prepared for keyword matching."""
    text = unicodedata.normalize("NFKC", text or "").lower().translate(_APOSTROPHES)
    return re.sub(r"\s+", " ", text).strip()


def compile_keyword(keyword: str) -> re.Pattern[str] | None:
    """Compile a keyword from the config into a regular expression.

    Rules (kept simple so the owner can edit the lists):
    * a plain word or phrase matches as a whole word/phrase: ``bot`` does not match ``bottle``;
    * a trailing ``*`` matches any ending: ``парс*`` matches ``парсер`` and ``парсинг``;
      in a phrase every word may have its own ``*``: ``карточк* товар*``;
    * spaces inside a phrase match any whitespace or a hyphen.
    """
    kw = normalize_for_match(keyword)
    words = [w for w in kw.split(" ") if w.strip("*")]
    if not words:
        return None
    parts = []
    for word in words:
        if word.endswith("*"):
            parts.append(re.escape(word.rstrip("*")) + r"\w*")
        else:
            parts.append(re.escape(word))
    body = r"[\s\-]+".join(parts)
    # A word boundary makes sense only next to a letter or digit: ".net core" and "c++" start
    # or end with punctuation and are matched as written.
    before = r"(?<![\w])" if kw[0].isalnum() or kw[0] == "_" else ""
    after = r"(?![\w])" if not words[-1].endswith("*") else ""
    try:
        return re.compile(rf"{before}{body}{after}", re.UNICODE)
    except re.error:  # pragma: no cover - escaped input cannot fail, kept as a safety net
        return None


# --- language guess ---------------------------------------------------------------------------

_UK_ONLY = set("іїєґ")
_RU_ONLY = set("ыэъ")
_UK_WORDS = {
    "та", "що", "це", "або", "потрібно", "потрібен", "потрібна", "треба", "зробити", "який",
    "яка", "які", "буде", "також", "бажано", "необхідно", "є", "від", "із", "чи", "можна",
    "завдання", "роботи", "терміново", "потрібні", "написати", "якщо", "має", "щоб",
}
_RU_WORDS = {
    "и", "что", "это", "или", "нужно", "нужен", "нужна", "надо", "сделать", "который",
    "которая", "которые", "будет", "также", "желательно", "необходимо", "есть", "от", "из", "ли",
    "можно", "задание", "работы", "срочно", "нужны", "написать", "требуется", "если", "чтобы",
}
_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)


def detect_language(text: str | None, default: str = "en") -> str:
    """Guess the language of a job text: ``uk``, ``ru`` or ``en``.

    A cheap heuristic that needs no extra packages: share of Cyrillic letters, then letters and
    frequent words that exist only in Ukrainian or only in Russian.
    """
    sample = normalize_for_match(text)[:4000]
    letters = [ch for ch in sample if ch.isalpha()]
    if len(letters) < 3:
        return default
    cyr = sum(1 for ch in letters if "\u0400" <= ch <= "\u04ff")
    if cyr / len(letters) < 0.3:
        return "en"
    uk = sum(1 for ch in letters if ch in _UK_ONLY)
    ru = sum(1 for ch in letters if ch in _RU_ONLY)
    words = _WORD_RE.findall(sample)
    uk += sum(2 for w in words if w in _UK_WORDS and w not in _RU_WORDS)
    ru += sum(2 for w in words if w in _RU_WORDS and w not in _UK_WORDS)
    if uk > ru:
        return "uk"
    if ru > uk:
        return "ru"
    return default if default in ("uk", "ru") else "ru"


# --- numbers ----------------------------------------------------------------------------------


def fmt_int(value: float) -> str:
    """1234567 -> '1 234 567' (narrow no-break spaces keep the number on one line)."""
    return f"{int(round(value)):,}".replace(",", "\u202f")


def fmt_amount(value: float) -> str:
    """Money without noise: 12.5 -> '12.5', 1200.0 -> '1 200', 0.75 -> '0.75'."""
    if abs(value) >= 100 or float(value).is_integer():
        return fmt_int(value)
    return f"{value:.2f}".rstrip("0").rstrip(".")
