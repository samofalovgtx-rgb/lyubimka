import pytest

from freelance_bot.textutil import (
    clean_text, compile_keyword, detect_language, esc, fmt_amount, fmt_int, normalize_for_match,
    one_line, strip_tags, summarize, truncate, utf16_len,
)


def test_strip_tags_removes_markup_and_scripts():
    raw = '<p>Need a <b>parser</b>, fast &amp; cheap</p><script>alert("x")</script><ul><li>one</li><li>two</li></ul>'
    text = strip_tags(raw)
    assert "<" not in text and ">" not in text
    assert "alert" not in text
    assert "parser, fast & cheap" in text
    assert "• one" in text and "• two" in text


def test_strip_tags_handles_double_encoded_markup():
    assert strip_tags("&amp;lt;b&amp;gt;bold&amp;lt;/b&amp;gt; text") == "bold text"


def test_strip_tags_drops_invisible_and_control_characters():
    assert strip_tags("pay\u200bpal\x00 \u202eevil") == "paypal evil"


def test_esc_escapes_everything_telegram_cares_about():
    assert esc('<b> & "x"') == "&lt;b&gt; &amp; \"x\"" or esc('<b> & "x"') == "&lt;b&gt; &amp; &quot;x&quot;"
    assert "<" not in esc("<script>")


def test_truncate_prefers_sentence_then_word_boundary():
    text = "First sentence is here. Second sentence is much longer and will not fit at all."
    assert truncate(text, 40) == "First sentence is here."
    cut = truncate("word " * 50, 23)
    assert cut.endswith("…") and len(cut) <= 23 and not cut[:-1].endswith(" wor")
    assert truncate("short", 100) == "short"
    assert truncate(None, 10) == ""


def test_summarize_is_short_and_single_paragraph():
    text = "Line one.\n\nLine two is here.\nLine three.\n" + "Tail. " * 200
    out = summarize(text, 120)
    assert len(out) <= 120 and "\n" not in out and out.startswith("Line one.")


def test_one_line_and_clean_text():
    assert one_line("a\n\n b\t c") == "a b c"
    assert clean_text("a\r\n\r\n\r\n\r\nb") == "a\n\nb"


def test_utf16_len_counts_emoji_as_two():
    assert utf16_len("a") == 1
    assert utf16_len("🚀") == 2


@pytest.mark.parametrize("keyword,text,expected", [
    ("bot", "need a telegram bot now", True),
    ("bot", "a bottle of water", False),
    ("telegram bot", "simple telegram-bot please", True),
    ("парс*", "нужен парсер цен", True),
    ("парс*", "нужен парсинг", True),
    ("крипт*", "написать скрипт на python", False),
    ("крипт*", "сайт про криптовалюты", True),
    ("java", "javascript developer", False),
    ("java", "java developer", True),
    ("c++", "c++ developer needed", True),
    ("c++", "c developer", False),
    ("c#", "need c# and unity", True),
    ("asp.net", "asp.net core api", True),
    (".net core", "migrate to .net core 8", True),
    ("1с", "доработка 1с бухгалтерии", True),
    ("карточ* товар*", "заполнить 50 карточек товаров", True),
    ("карт* товар*", "додати 150 карток товарів", True),
    ("форм* зворотного зв'язку", "не працює форма зворотного зв’язку", True),
    ("сайт*", "поправить на сайте меню", True),
    ("nda", "standard agenda item", False),
])
def test_compile_keyword(keyword, text, expected):
    pattern = compile_keyword(keyword)
    assert pattern is not None
    assert bool(pattern.search(normalize_for_match(text))) is expected


def test_compile_keyword_ignores_empty():
    assert compile_keyword("   ") is None
    assert compile_keyword("*") is None


@pytest.mark.parametrize("text,expected", [
    ("Потрібно зверстати лендінг за макетом, який є у Figma", "uk"),
    ("Нужно сверстать лендинг по макету, который есть в Figma", "ru"),
    ("Need a landing page from a Figma design", "en"),
    ("Нужен Telegram-бот для записи клиентов в салон", "ru"),
    ("Потрібен парсер оголошень", "uk"),
    ("", "en"),
])
def test_detect_language(text, expected):
    assert detect_language(text, default="en") == expected


def test_number_formatting():
    assert fmt_int(1500).replace("\u202f", " ") == "1 500"
    assert fmt_amount(30.0) == "30"
    assert fmt_amount(12.5) in ("12.5", "12,5")
