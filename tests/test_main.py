import json
from datetime import UTC, datetime
from email.message import EmailMessage
from functools import partial
from pathlib import Path

import anthropic
import httpx2
import pytest

import digest.__main__ as main_module
from digest.config import load_config
from digest.models import SOURCE_ORDER, Item

CONFIG = load_config(Path(__file__).parent.parent / "config.toml")
SINCE = datetime(2026, 12, 14, tzinfo=UTC)
ITEM = Item(source="github", title="a/b", url="https://github.com/a/b")
# A Monday in winter, when the 09:00 UTC cron is the one that sends.
WINTER_MONDAY = datetime(2027, 1, 4, 9, 5, tzinfo=UTC)
DUE_CRON = "0 9 * * 1"
NOT_DUE_CRON = "0 8 * * 1"


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return WINTER_MONDAY.astimezone(tz)


@pytest.fixture(autouse=True)
def local_run(monkeypatch: pytest.MonkeyPatch):
    """Start every test as a run outside GitHub Actions."""
    monkeypatch.delenv("EVENT_NAME", raising=False)
    monkeypatch.delenv("EVENT_SCHEDULE", raising=False)


def prepare_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr("sys.argv", ["digest", *args])
    # The developer's real .env must not leak into the test.
    monkeypatch.setattr(main_module, "load_dotenv", lambda path: None)
    monkeypatch.setattr(main_module, "datetime", FrozenDatetime)
    monkeypatch.setenv("GMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "secret-password")


def forbid_collecting_and_sending(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*args: object) -> None:
        pytest.fail("collected or sent")

    monkeypatch.setattr(main_module, "run_collectors", unexpected)
    monkeypatch.setattr(main_module, "send_email", unexpected)


def fake_digest(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    """Fake a degraded digest and the sending; return the list that receives sent messages."""
    sent: list[EmailMessage] = []
    monkeypatch.setattr(main_module, "build_digest", lambda config, since: ("Body", True))
    monkeypatch.setattr(
        main_module, "send_email", lambda message, address, password: sent.append(message)
    )
    return sent


def build(
    monkeypatch: pytest.MonkeyPatch, items: list[Item], response: httpx2.Response | Exception
) -> tuple[str, bool, list[httpx2.Request]]:
    """Run build_digest on `items` with every Claude request answered by `response`.

    An exception is raised instead. Returns the Markdown, whether it is degraded, and the requests
    made.
    """
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if isinstance(response, Exception):
            raise response
        return response

    # The real class with the arguments the code gives it, only without a network.
    client_with_fake_transport = partial(
        anthropic.Anthropic,
        api_key="test",
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle)),
    )
    monkeypatch.setattr(anthropic, "Anthropic", client_with_fake_transport)
    monkeypatch.setattr(main_module, "run_collectors", lambda config, since: (items, []))
    text, degraded = main_module.build_digest(CONFIG, SINCE)
    return text, degraded, requests


def claude_answer(plan: object) -> httpx2.Response:
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [{"type": "text", "text": json.dumps(plan)}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 20},
    }
    return httpx2.Response(200, json=body)


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, html="<html>Bad gateway</html>"),
        httpx2.Response(
            200, content=b'{"id": "msg_1", "con', headers={"content-type": "application/json"}
        ),
    ],
    ids=["html", "truncated json"],
)
def test_malformed_response_is_degraded(monkeypatch: pytest.MonkeyPatch, response: httpx2.Response):
    text, degraded, _ = build(monkeypatch, [ITEM], response)

    assert degraded
    assert "[a/b](https://github.com/a/b)" in text


def test_claude_timeout_is_degraded_within_the_job_limit(monkeypatch: pytest.MonkeyPatch):
    text, degraded, requests = build(monkeypatch, [ITEM], httpx2.ReadTimeout("timed out"))

    assert degraded
    assert "[a/b](https://github.com/a/b)" in text
    assert [request.extensions["timeout"]["read"] for request in requests] == [180, 180]


def test_only_unknown_ids_is_degraded(monkeypatch: pytest.MonkeyPatch):
    entry = {"headline": "Headline", "line": "Line", "item_ids": ["i99"]}
    response = claude_answer({"sections": [{"name": "Research", "entries": [entry]}]})

    text, degraded, _ = build(monkeypatch, [ITEM], response)

    assert degraded
    assert "Quiet week" not in text
    assert "[a/b](https://github.com/a/b)" in text


def test_no_items_makes_no_claude_call(monkeypatch: pytest.MonkeyPatch):
    text, degraded, requests = build(monkeypatch, [], claude_answer({"sections": []}))

    assert requests == []
    assert not degraded
    assert "Quiet week" in text


@pytest.mark.parametrize("value", [None, ""], ids=["missing", "empty"])
@pytest.mark.parametrize("name", ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"])
def test_missing_gmail_variable_exits_before_collecting(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
):
    def unexpected(*args: object) -> None:
        pytest.fail("collected before checking the Gmail variables")

    monkeypatch.setattr("sys.argv", ["digest"])
    # The developer's real .env must not fill the variable back in.
    monkeypatch.setattr(main_module, "load_dotenv", lambda path: None)
    monkeypatch.setattr(main_module, "run_collectors", unexpected)
    monkeypatch.setenv("GMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "secret-password")
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)

    with pytest.raises(SystemExit) as exit_info:
        main_module.main()

    message = str(exit_info.value)
    assert name in message
    assert "me@example.com" not in message
    assert "secret-password" not in message


def test_not_due_schedule_exits_cleanly(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    prepare_main(monkeypatch)
    forbid_collecting_and_sending(monkeypatch)
    # A skipped run needs no secrets, so this also shows that the check comes first.
    monkeypatch.delenv("GMAIL_APP_PASSWORD")
    monkeypatch.setenv("EVENT_NAME", "schedule")
    monkeypatch.setenv("EVENT_SCHEDULE", NOT_DUE_CRON)

    main_module.main()

    assert NOT_DUE_CRON in caplog.text


def test_unknown_cron_fails(monkeypatch: pytest.MonkeyPatch):
    prepare_main(monkeypatch)
    forbid_collecting_and_sending(monkeypatch)
    monkeypatch.setenv("EVENT_NAME", "schedule")
    monkeypatch.setenv("EVENT_SCHEDULE", "0 7 * * 1")

    with pytest.raises(SystemExit) as exit_info:
        main_module.main()

    # A string as the exit code is printed to stderr and exits with status 1.
    assert "0 7 * * 1" in str(exit_info.value.code)


@pytest.mark.parametrize(
    "environment",
    [
        {},
        {"EVENT_NAME": ""},
        {"EVENT_NAME": "workflow_dispatch", "EVENT_SCHEDULE": ""},
        {"EVENT_NAME": "schedule", "EVENT_SCHEDULE": DUE_CRON},
    ],
    ids=["local", "empty event", "manual", "due schedule"],
)
def test_degraded_digest_is_sent_with_prefix(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str]
):
    prepare_main(monkeypatch)
    sent = fake_digest(monkeypatch)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)

    main_module.main()

    assert [message["Subject"].startswith("[degraded] ") for message in sent] == [True]


def test_dry_run_sends_nothing(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    prepare_main(monkeypatch, "--dry-run")
    sent = fake_digest(monkeypatch)
    # The schedule check is only for sending, so a dry run happens even now.
    monkeypatch.setenv("EVENT_NAME", "schedule")
    monkeypatch.setenv("EVENT_SCHEDULE", NOT_DUE_CRON)

    main_module.main()

    assert sent == []
    assert "Subject: [degraded] " in capsys.readouterr().out


def test_collect_only_counts_pages_per_source(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    prepare_main(monkeypatch, "--collect-only")
    page = "https://example.com/a"
    items = [
        Item(source="hn", title="Repost", url=f"{page}/", score=100),
        Item(source="hn", title="Popular", url=page, score=300),
        Item(source="hn", title="Broken", url=""),
        Item(source="rss", title="Post", url=page),
    ]
    failed = ["RSS (openai.com)", "reddit"]
    # Its own sources, so that turning one off in config.toml doesn't break this test.
    config = CONFIG.model_copy(update={"enabled_sources": list(SOURCE_ORDER)})
    monkeypatch.setattr(main_module, "load_config", lambda: config)
    monkeypatch.setattr(main_module, "run_collectors", lambda config, since: (items, failed))

    main_module.main()

    out = capsys.readouterr().out
    # Repeats within a source are merged; the same page in two sources counts in both.
    assert "hn: 1 items" in out
    assert "Popular" in out
    assert "Repost" not in out
    assert "rss: 1 items" in out
    assert "reddit: failed" in out
    assert "Failed sources: RSS (openai.com), reddit" in out
