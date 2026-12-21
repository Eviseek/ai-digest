from datetime import UTC, datetime

from digest.models import Item, Source
from digest.select import rank_sources, select_items

PAGE = "https://openai.com/index/launch"
THREAD = "https://news.ycombinator.com/item?id=1"


def hn_item(url: str, score: float, discussion_url: str | None = None) -> Item:
    return Item(source="hn", title="HN", url=url, score=score, discussion_url=discussion_url)


def rss_item(url: str, day: int = 15) -> Item:
    published = datetime(2026, 12, day, tzinfo=UTC)
    return Item(source="rss", title="RSS", url=url, published_at=published)


def test_select_items_quota_and_ids():
    items = [
        Item(source="github", title=f"repo {n}", url=f"https://github.com/a/{n}", score=n)
        for n in range(20)
    ]

    result = select_items(items, {"github": 15})

    assert [item.score for item in result] == list(range(19, 4, -1))
    assert [item.id for item in result] == [f"i{n}" for n in range(1, 16)]


def test_page_cut_from_one_source_survives_through_another():
    items = [
        hn_item("https://example.com/popular", 500),
        hn_item(f"{PAGE}/?utm_source=hn", 120, THREAD),
        rss_item(PAGE),
    ]

    result = select_items(items, {"hn": 1, "rss": 1})

    assert [(item.source, item.url) for item in result] == [
        ("hn", "https://example.com/popular"),
        ("rss", PAGE),
    ]
    assert result[1].discussion_url == THREAD


def test_page_selected_by_two_sources_appears_once():
    items = [rss_item(PAGE), rss_item("https://example.com/b", 14), hn_item(PAGE, 500, THREAD)]

    result = select_items(items, {"hn": 1, "rss": 2})

    # The merged page's slot is not refilled, and IDs have no gap.
    assert [(item.id, item.source, item.url) for item in result] == [
        ("i1", "hn", PAGE),
        ("i2", "rss", "https://example.com/b"),
    ]


def test_same_page_takes_one_slot_of_its_source():
    items = [
        hn_item(PAGE, 200, THREAD),
        hn_item(f"{PAGE}/", 300, "https://news.ycombinator.com/item?id=2"),
        hn_item("https://example.com/b", 100),
        hn_item("https://example.com/c", 50),
    ]
    quotas: dict[Source, int] = {"hn": 2}

    result = select_items(items, quotas)

    # The more popular submission stands for the page.
    assert [item.score for item in result] == [300, 100]


def test_unusable_url_takes_no_slot():
    items = [hn_item("http://[abc", 300), hn_item("", 200), hn_item(PAGE, 100)]

    assert [item.url for item in select_items(items, {"hn": 1})] == [PAGE]


def test_rss_is_ordered_newest_first():
    undated = Item(source="rss", title="undated", url="https://example.com/undated")
    items = [undated, *(rss_item(f"https://example.com/{day}", day) for day in (15, 18, 16))]

    ranked = rank_sources(items)["rss"]

    assert [item.url.rpartition("/")[2] for item in ranked] == ["18", "16", "15", "undated"]
