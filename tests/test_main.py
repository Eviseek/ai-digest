import json
from datetime import UTC, datetime
from pathlib import Path

import anthropic
import httpx2
import pytest

import digest.__main__ as main_module
from digest.config import load_config
from digest.models import Item

CONFIG = load_config(Path(__file__).parent.parent / "config.toml")
SINCE = datetime(2026, 12, 14, tzinfo=UTC)
ITEM = Item(source="github", title="a/b", url="https://github.com/a/b")


def build(
    monkeypatch: pytest.MonkeyPatch, items: list[Item], response: httpx2.Response
) -> tuple[str, bool, int]:
    """Run build_digest on `items` with every Claude request answered by `response`.

    Returns the Markdown, whether it is degraded, and the number of requests made.
    """
    requests: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return response

    client = anthropic.Anthropic(
        api_key="test",
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handle)),
    )
    monkeypatch.setattr(anthropic, "Anthropic", lambda: client)
    monkeypatch.setattr(main_module, "run_collectors", lambda config, since: (items, []))
    text, degraded = main_module.build_digest(CONFIG, SINCE)
    return text, degraded, len(requests)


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


def test_only_unknown_ids_is_degraded(monkeypatch: pytest.MonkeyPatch):
    entry = {"headline": "Headline", "line": "Line", "item_ids": ["i99"]}
    response = claude_answer({"sections": [{"name": "Research", "entries": [entry]}]})

    text, degraded, _ = build(monkeypatch, [ITEM], response)

    assert degraded
    assert "Quiet week" not in text
    assert "[a/b](https://github.com/a/b)" in text


def test_no_items_makes_no_claude_call(monkeypatch: pytest.MonkeyPatch):
    text, degraded, requests = build(monkeypatch, [], claude_answer({"sections": []}))

    assert requests == 0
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
