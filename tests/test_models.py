from pathlib import Path

from digest.config import load_config
from digest.models import Item, dedupe, normalize_url

REPO_ROOT = Path(__file__).parent.parent


def test_normalize_url():
    assert normalize_url("https://www.GitHub.com/a/b/?utm_source=x#readme") == (
        "https://github.com/a/b"
    )
    assert normalize_url("https://example.com/p?id=5&utm_medium=y") == (
        "https://example.com/p?id=5"
    )


def test_dedupe_prefers_source_order_and_keeps_discussion():
    hn = Item(
        source="hn",
        title="Show HN: b",
        url="https://www.github.com/a/b/",
        discussion_url="https://news.ycombinator.com/item?id=1",
    )
    github = Item(source="github", title="a/b", url="https://github.com/a/b")

    result = dedupe([hn, github])

    assert len(result) == 1
    assert result[0].source == "github"
    assert result[0].discussion_url == "https://news.ycombinator.com/item?id=1"


def test_load_config():
    config = load_config(REPO_ROOT / "config.toml")

    assert config.quotas["github"] == 15


def test_dedupe_drops_unusable_urls():
    malformed = Item(source="rss", title="bad", url="http://[abc")
    empty = Item(source="rss", title="empty", url="")
    good = Item(source="rss", title="good", url="https://example.com/a")

    assert dedupe([malformed, empty, good]) == [good]
