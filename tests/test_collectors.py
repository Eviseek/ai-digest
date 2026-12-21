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


def fixture_client(name: str) -> httpx.Client:
    """Return a client that answers every request with the fixture `name`."""
    body = json.loads((FIXTURES / name).read_text())
    return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)))


def test_github_parses_fixture():
    raw = json.loads((FIXTURES / "github_search.json").read_text())["items"]

    items = github.fetch(fixture_client("github_search.json"), config(), SINCE)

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
    raw = json.loads((FIXTURES / "hn_search.json").read_text())["hits"]

    items = hn.fetch(fixture_client("hn_search.json"), config(), SINCE)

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
