import json
from typing import Any

import anthropic
import httpx2
import pytest

from digest.models import Item
from digest.summarize import SummarizeError, summarize

ITEMS = [Item(id="i1", source="github", title="a/b", url="https://github.com/a/b")]


def fake_client(text: str | None, stop_reason: str = "end_turn") -> anthropic.Anthropic:
    """Return a real SDK client whose every request is answered locally with `text`."""
    body: dict[str, Any] = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [] if text is None else [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 20},
    }
    transport = httpx2.MockTransport(lambda request: httpx2.Response(200, json=body))
    return anthropic.Anthropic(
        api_key="test", http_client=anthropic.DefaultHttpxClient(transport=transport)
    )


@pytest.mark.parametrize(
    ("text", "stop_reason"),
    [
        (None, "refusal"),
        ("I can't help with that.", "refusal"),
        ('{"sections": []}', "refusal"),
        ('{"sections": [', "max_tokens"),
        ('{"sections": []}', "max_tokens"),
        (None, "end_turn"),
        ('{"sections": [{"name": "Other", "entries": []}]}', "end_turn"),
    ],
)
def test_summarize_failures(text: str | None, stop_reason: str):
    with pytest.raises(SummarizeError):
        summarize(ITEMS, fake_client(text, stop_reason))


def test_summarize_without_credentials():
    client = fake_client('{"sections": []}')
    client.api_key = None

    with pytest.raises(SummarizeError, match="ANTHROPIC_API_KEY"):
        summarize(ITEMS, client)


def test_summarize_accepts_other_capitalization():
    # Structured outputs on Claude 5.5 may change the case of enum values.
    text = json.dumps({"sections": [{"name": "Tools & Skills Going Viral", "entries": []}]})

    plan, usage = summarize(ITEMS, fake_client(text))

    assert plan.sections[0].name == "Tools & skills going viral"
    assert usage.input_tokens == 100
