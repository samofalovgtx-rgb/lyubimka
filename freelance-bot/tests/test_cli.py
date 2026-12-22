"""Command line: the paths GitHub Actions and start.bat depend on."""

from __future__ import annotations

import io

import pytest

from freelance_bot import cli
from freelance_bot.demo import FixtureHttp, fixture_now
from freelance_bot.logsafe import annotation, redact
from freelance_bot.selftest import MAX_CHARS, MAX_PER_LEVEL, Report, run_selftest
from freelance_bot.state import decrypt_state
from freelance_bot.telegram.fake import FakeTelegram

from conftest import FH_TOKEN, OWNER, TOKEN


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "FREELANCEHUNT_TOKEN", "FREELANCER_OAUTH_TOKEN",
                 "ANTHROPIC_API_KEY", "GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY", "FREELANCE_BOT_LINGER_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FREELANCE_BOT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(cli, "load_dotenv", lambda path=None: [])          # never read a real .env in tests
    return tmp_path


def test_missing_token_is_a_notice_not_a_failure(env, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    summary = env / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert cli.main(["run-once"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("::notice title=freelance-bot::TELEGRAM_BOT_TOKEN is not set yet")
    assert "New repository secret" in summary.read_text(encoding="utf-8")
    assert not (env / "data").exists()


def test_a_mistyped_token_fails_clearly_without_printing_it(env, monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "my-token-pasted-wrong")
    assert cli.main(["run-once"]) == 1
    out = capsys.readouterr().out
    assert "does not look like a bot token" in out and "my-token-pasted-wrong" not in out


def patch_network(monkeypatch, tg):
    monkeypatch.setattr(cli, "TelegramAPI", lambda token: tg)
    monkeypatch.setattr(cli.HttpClient, "from_config", classmethod(lambda cls, cfg, **kw: FixtureHttp()))


def test_run_once_writes_only_an_encrypted_state_and_a_counts_only_log(env, monkeypatch, capsys):
    tg = FakeTelegram()
    tg.push_message("/start", chat_id=OWNER)
    patch_network(monkeypatch, tg)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("FREELANCEHUNT_TOKEN", FH_TOKEN)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    summary = env / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    assert cli.main(["run-once"]) == 0
    assert len(tg.sent) >= 3                                                  # start, hello, jobs
    files = sorted(p.name for p in (env / "data").iterdir())
    assert files == ["state.enc"]
    blob = (env / "data" / "state.enc").read_bytes()
    assert str(OWNER).encode() not in blob and b"freelancer" not in blob
    assert decrypt_state(blob, TOKEN)["owner_chat_id"] == OWNER

    public = capsys.readouterr().out + summary.read_text(encoding="utf-8")
    for private in (TOKEN, FH_TOKEN, str(OWNER), "landing", "Telegram-бот", "Зверстати"):
        assert private not in public, private
    assert "cycle: fetched=" in public and "| Messages sent |" in public

    assert cli.main(["run-once"]) == 0                                        # the second run loads the state
    assert "state loaded" in capsys.readouterr().out


def test_a_rejected_token_makes_the_run_red(env, monkeypatch, capsys):
    tg = FakeTelegram()
    tg.fail_next("getUpdates", 401, "Unauthorized")
    patch_network(monkeypatch, tg)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    assert cli.main(["run-once"]) == 1
    out = capsys.readouterr().out
    assert "rejected the bot token" in out and TOKEN not in out


def test_dry_run_shows_messages_offline(env, capsys):
    assert cli.main(["run-once", "--dry-run", "--say", "/lang uk"]) == 0
    out = capsys.readouterr().out
    assert "message 1" in out and "Fix responsive layout" in out and "[ Відгукнувся ✅ ]" in out
    assert "dry run: " in out and "nothing left this computer" in out


def test_setup_saves_the_token_to_env_file(env, monkeypatch, capsys):
    env_file = env / ".env"
    env_file.write_text("# my notes\nOTHER=1\nTELEGRAM_BOT_TOKEN=old\n", encoding="utf-8")
    answers = iter(["not a token", f'"{TOKEN}"'])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(cli, "load_dotenv", lambda path=None: [])
    assert cli.main(["setup", "--env-file", str(env_file)]) == 0
    assert env_file.read_text(encoding="utf-8") == f"# my notes\nOTHER=1\nTELEGRAM_BOT_TOKEN={TOKEN}\n"
    assert TOKEN not in capsys.readouterr().out


def test_linger_setting_is_bounded(monkeypatch):
    assert cli._linger_seconds("90") == 90 and cli._linger_seconds("99999") == cli.MAX_LINGER
    assert cli._linger_seconds("-5") == 0 and cli._linger_seconds("soon") == 0
    monkeypatch.setenv(cli.ENV_LINGER, "240")
    assert cli._linger_seconds(None) == 240


def test_ci_annotate_turns_pytest_output_into_annotations(tmp_path, capsys):
    ok = tmp_path / "ok.txt"
    ok.write_text("....\n===== 212 passed in 3.21s =====\n", encoding="utf-8")
    assert cli.main(["ci-annotate", str(ok), "0"]) == 0
    assert capsys.readouterr().out.strip() == "::notice title=unit tests::212 passed in 3.21s"
    bad = tmp_path / "bad.txt"
    bad.write_text("E   AssertionError: assert 1 == 2\ntests/test_x.py:10: AssertionError\n"
                   "FAILED tests/test_x.py::test_a - AssertionError\n=== 1 failed, 5 passed in 1s ===\n", encoding="utf-8")
    cli.main(["ci-annotate", str(bad), "1"])
    out = capsys.readouterr().out
    assert out.startswith("::error title=unit tests::1 failed, 5 passed in 1s%0AFAILED tests/test_x.py::test_a")
    assert "::error title=unit tests%3A details::" in out
    cli.main(["ci-annotate", str(tmp_path / "missing.txt"), "2"])
    assert "no test output" in capsys.readouterr().out


# --- the live self-test (here: against the example files) ------------------------------------------------


def test_selftest_reports_every_source_in_compact_annotations(env):
    stream = io.StringIO()
    assert run_selftest(http=FixtureHttp(), stream=stream) == 0
    lines = stream.getvalue().strip().splitlines()
    assert lines[-1].startswith("selftest ") and "worst level: notice" in lines[-1]
    lines = lines[:-1]
    assert lines and all(line.startswith(("::notice ", "::warning ", "::error ")) for line in lines)
    assert all(len(line) <= 3200 for line in lines)
    for level in ("notice", "warning", "error"):
        assert sum(line.startswith(f"::{level} ") for line in lines) <= MAX_PER_LEVEL
    text = stream.getvalue()
    for expected in ("freelancer", "freelancehunt", "NBU", "freelance_ua", "items", "HTTP 200"):
        assert expected in text, expected


def test_selftest_never_fails_the_job_when_sites_are_down(env):
    stream = io.StringIO()
    assert run_selftest(http=FixtureHttp({}), stream=stream) == 0
    assert "::error " in stream.getvalue() or "::warning " in stream.getvalue()
    assert run_selftest(strict=True, http=FixtureHttp({}), stream=io.StringIO()) == 1


def test_report_merges_extra_findings_and_cuts_long_ones():
    report = Report()
    for index in range(12):
        report.add("warning", f"finding {index}", ["x" * 5000])
    lines = report.render()
    assert len(lines) == MAX_PER_LEVEL and all(len(line) <= MAX_CHARS + 200 for line in lines)
    assert "more results" in lines[-1] and report.worst() == "warning"


def test_log_helpers_mask_secrets():
    text = redact(f"token {TOKEN} and Bearer abcdefghijklmnop1234 and sk-ant-api03-abcdefgh", [FH_TOKEN])
    assert TOKEN not in text and "abcdefghijklmnop1234" not in text and "sk-ant-api03" not in text
    assert redact(f"x {FH_TOKEN} y", [FH_TOKEN]) == "x *** y"
    assert annotation("warning", "a:b,c", "line1\nline2 100%") == "::warning title=a%3Ab%2Cc::line1%0Aline2 100%25"
    assert len(annotation("notice", "t", "y" * 9000)) < 3100


def test_fixture_clock_is_a_tuesday_noon_in_kyiv():
    assert fixture_now().isoformat() == "2026-12-22T10:00:00+00:00" and fixture_now().weekday() == 1
