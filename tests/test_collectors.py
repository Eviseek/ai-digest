import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from digest import collectors
from digest.collectors import github, hn, huggingface, reddit, rss, run_collectors
from digest.config import Config, load_config
from digest.models import Item

REPO_ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
SINCE = datetime(2026, 12, 14, tzinfo=UTC)


def config(**overrides: object) -> Config:
    return load_config(REPO_ROOT / "config.toml").model_copy(update=overrides)


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text())


def mock_client(body: object, requests: list[httpx.Request] | None = None) -> httpx.Client:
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


def feed_client(feeds: dict[str, httpx.Response]) -> httpx.Client:
    """Return a client that answers each URL with its response in `feeds`."""
    return httpx.Client(transport=httpx.MockTransport(lambda r: feeds[str(r.url)]))


def test_hf_models_parses_fixture():
    body = load_fixture("hf_models.json")
    requests: list[httpx.Request] = []
    # Trending now is what counts, so a model created before the lookback stays in.
    since = datetime(2027, 1, 1, tzinfo=UTC)

    items = huggingface.fetch_models(mock_client(body + body[:1], requests), config(), since)

    assert [dict(request.url.params) for request in requests] == [
        {"sort": "trendingScore", "limit": "30"}
    ]
    assert len(items) == len(body)
    for item, model in zip(items, body, strict=True):
        assert item.source == "hf_models"
        assert item.title == model["id"]
        assert item.url == f"https://huggingface.co/{model['id']}"
        assert item.score == model["trendingScore"]
        assert item.published_at is not None
        assert item.published_at.tzinfo is not None


def test_hf_papers_parses_fixture():
    body = load_fixture("hf_daily_papers.json")
    requests: list[httpx.Request] = []
    since = datetime(2026, 12, 19, tzinfo=UTC)

    items = huggingface.fetch_papers(mock_client(body, requests), config(), since)

    # One request per day from `since` to today, because one page holds only about two days.
    days = [date.fromisoformat(request.url.params["date"]) for request in requests]
    today = datetime.now(UTC).date()
    assert days == [date(2026, 12, 19) + timedelta(n) for n in range(len(days))]
    assert days[-1] == today
    assert {request.url.params["limit"] for request in requests} == {"100"}

    # The last fixture entry appeared on 2026-12-18, before `since`.
    recent = body[:-1]
    assert len(items) == len(recent)
    for item, entry in zip(items, recent, strict=True):
        paper = entry["paper"]
        assert item.source == "hf_papers"
        assert item.title == " ".join(paper["title"].split())
        assert item.url == f"https://huggingface.co/papers/{paper['id']}"
        assert item.score == paper["upvotes"]
        assert 0 < len(item.description) <= 300
        assert item.published_at == datetime(2026, 12, 21, tzinfo=UTC)


def test_rss_parses_fixture():
    url = "https://example.com/feed.xml"
    xml = (FIXTURES / "rss_openai.xml").read_bytes()
    client = feed_client({url: httpx.Response(200, content=xml)})

    items = rss.fetch(client, config(rss_feeds=[url]), SINCE)

    # The third entry in the fixture is years old.
    assert len(items) == 2
    for item in items:
        assert item.source == "rss"
        assert item.title
        assert item.url.startswith("https://openai.com/")
        assert item.score == 0
        assert item.description
        assert "<" not in item.description
        assert item.published_at is not None
        assert item.published_at >= SINCE
        assert item.published_at.utcoffset() == timedelta(0)


def test_rss_reads_atom_dates_and_shortens_html():
    url = "https://example.com/atom.xml"
    html = "&lt;p&gt;Tom &amp;amp; Jerry&lt;/p&gt;&lt;p&gt;" + "word " * 200 + "&lt;/p&gt;"
    entry = (
        "<entry><title>Post</title><link href='https://example.com/{0}'/>"
        "<updated>{1}</updated><summary type='html'>" + html + "</summary></entry>"
    )
    atom = (
        "<feed xmlns='http://www.w3.org/2005/Atom'>"
        + entry.format("new", "2026-12-15T01:30:00+02:00")
        + entry.format("new", "2026-12-15T01:30:00+02:00")
        + "<entry><title>Undated</title><link href='https://example.com/undated'/></entry>"
        + "</feed>"
    )
    client = feed_client({url: httpx.Response(200, text=atom)})

    [item] = rss.fetch(client, config(rss_feeds=[url]), SINCE)

    assert item.published_at == datetime(2026, 12, 14, 23, 30, tzinfo=UTC)
    assert item.description.startswith("Tom & Jerry word word")
    assert len(item.description) <= 300


def test_rss_skips_bad_feeds_and_follows_redirects(caplog):
    good = "https://example.com/moved.xml"
    down = "https://example.com/down.xml"
    garbage = "https://example.com/garbage.xml"
    xml = (FIXTURES / "rss_openai.xml").read_bytes()
    client = feed_client(
        {
            down: httpx.Response(500),
            garbage: httpx.Response(200, text="<html>not a feed"),
            good: httpx.Response(301, headers={"Location": "https://example.com/new.xml"}),
            "https://example.com/new.xml": httpx.Response(200, content=xml),
        }
    )

    items = rss.fetch(client, config(rss_feeds=[down, garbage, good]), SINCE)

    assert len(items) == 2
    assert down in caplog.text
    assert garbage in caplog.text


def test_rss_raises_when_every_feed_fails():
    url = "https://example.com/down.xml"
    client = feed_client({url: httpx.Response(500)})

    with pytest.raises(RuntimeError):
        rss.fetch(client, config(rss_feeds=[url]), SINCE)


def test_reddit_parses_fixture():
    body = load_fixture("reddit_top.json")
    posts = [child["data"] for child in body["data"]["children"]]
    requests: list[httpx.Request] = []

    items = reddit.fetch(mock_client(body, requests), config(), SINCE)

    assert [request.url.path for request in requests] == [
        f"/r/{sub}/top.json" for sub in config().reddit_subs
    ]
    assert dict(requests[0].url.params) == {"t": "week", "limit": "25", "raw_json": "1"}

    # Both subs return the same listing; the stickied and the old post are left out.
    expected = posts[1:3]
    assert len(items) == len(expected)
    for item, post in zip(items, expected, strict=True):
        assert item.source == "reddit"
        assert item.title == post["title"]
        assert item.url == post["url"]
        assert item.discussion_url == f"https://www.reddit.com{post['permalink']}"
        assert item.score == post["ups"]
        assert item.published_at is not None
        assert item.published_at.tzinfo is not None
    assert items[1].description == "Two GPUs. And patience."


@pytest.mark.parametrize(
    "fetch", [huggingface.fetch_models, huggingface.fetch_papers, reddit.fetch]
)
def test_unexpected_json_raises(fetch):
    with pytest.raises((KeyError, TypeError)):
        fetch(mock_client({"error": "changed"}), config(), SINCE)


@pytest.mark.parametrize(
    "fetch", [huggingface.fetch_models, huggingface.fetch_papers, reddit.fetch]
)
def test_http_error_raises(fetch):
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403)))

    with pytest.raises(httpx.HTTPStatusError):
        fetch(client, config(), SINCE)
