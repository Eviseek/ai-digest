import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

from digest import collectors
from digest.collectors import github, hn, run_collectors
from digest.config import Config, load_config
from digest.models import Item

REPO_ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
SINCE = datetime(2026, 12, 14, tzinfo=UTC)


def config(**overrides: object) -> Config:
    return load_config(REPO_ROOT / "config.toml").model_copy(update=overrides)


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text())


def mock_client(body: dict, requests: list[httpx.Request] | None = None) -> httpx.Client:
    """Return a client that answers every request with `body` and records it in `requests`."""

    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        return httpx.Response(200, json=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_github_parses_fixture():
    body = load_fixture("github_search.json")
    raw = body["items"]
    requests: list[httpx.Request] = []

    items = github.fetch(mock_client(body, requests), config(), SINCE)

    assert [request.url.params["q"] for request in requests] == [
        f"created:>=2026-12-14T00:00:00Z topic:{topic}" for topic in config().github_topics
    ]

    # Every topic query returns the same fixture, so each repo must appear only once.
    assert len(items) == len(raw)
    first = items[0]
    assert first.source == "github"
    assert first.title == raw[0]["full_name"]
    assert first.url == raw[0]["html_url"]
    assert first.score == raw[0]["stargazers_count"]
    assert first.description == raw[0]["description"]
    assert first.published_at is not None
    assert first.published_at.tzinfo is not None


def test_hn_parses_fixture():
    body = load_fixture("hn_search.json")
    raw = list(body["hits"])
    # Algolia can return loose matches, so add one that the title filter has to remove.
    body["hits"].append(raw[0] | {"objectID": "1", "title": "He said the aide left"})
    requests: list[httpx.Request] = []

    items = hn.fetch(mock_client(body, requests), config(hn_min_points=123), SINCE)

    # 1797206400 is SINCE as a Unix timestamp.
    assert [request.url.params["numericFilters"] for request in requests] == [
        "created_at_i>1797206400,points>123"
    ] * len(config().hn_keywords)
    assert len(items) == len(raw)
    by_title = {item.title: item for item in items}
    for hit in raw:
        item = by_title[hit["title"]]
        discussion = f"https://news.ycombinator.com/item?id={hit['objectID']}"
        assert item.source == "hn"
        assert item.url == hit.get("url", discussion)
        assert item.discussion_url == discussion
        assert item.score == hit["points"]
        assert item.published_at is not None
        assert item.published_at.tzinfo is not None
    assert any("url" not in hit for hit in raw)


def test_hn_keyword_filter_matches_whole_words():
    matches = hn.keyword_pattern(["AI", "LLM", "GPT", "agent"]).search

    hits = ["New ai tool", "LLMs are odd", "Coding Agents", "GPT-5 is out"]
    misses = ["He said no", "A nurse's aide", "Reagents in stock", "Maintain it"]
    assert all(matches(title) for title in hits)
    assert not any(matches(title) for title in misses)


def test_run_collectors_survives_failing_source(monkeypatch):
    survivor = Item(source="hn", title="AI story", url="https://example.com/a")

    def fail(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
        raise RuntimeError("source is down")

    def succeed(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
        return [survivor]

    monkeypatch.setitem(collectors.COLLECTORS, "github", fail)
    monkeypatch.setitem(collectors.COLLECTORS, "hn", succeed)

    # "rss" is enabled but has no collector here, so it is neither run nor failed.
    monkeypatch.delitem(collectors.COLLECTORS, "rss", raising=False)

    items, failed = run_collectors(config(enabled_sources=["github", "hn", "rss"]), SINCE)

    assert items == [survivor]
    assert failed == ["github"]
