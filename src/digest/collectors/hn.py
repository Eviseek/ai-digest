import re
from datetime import UTC, datetime

import httpx

from digest.config import Config
from digest.models import Item

SEARCH_URL = "https://hn.algolia.com/api/v1/search"
ITEM_URL = "https://news.ycombinator.com/item?id="


def keyword_pattern(keywords: list[str]) -> re.Pattern[str]:
    """Match any of `keywords` as a whole word, ignoring case, with an optional plural "s"."""
    words = "|".join(re.escape(keyword) for keyword in keywords)
    return re.compile(rf"(?<!\w)(?:{words})s?(?!\w)", re.IGNORECASE)


def fetch(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
    """Return popular stories since `since` whose title has a keyword, one search per keyword."""
    # Algolia also matches typos, prefixes, URLs and authors, so titles are checked again here.
    pattern = keyword_pattern(config.hn_keywords)

    items: dict[str, Item] = {}
    for keyword in config.hn_keywords:
        response = client.get(
            SEARCH_URL,
            params={
                "tags": "story",
                "numericFilters": (
                    f"created_at_i>{int(since.timestamp())},points>{config.hn_min_points}"
                ),
                "query": keyword,
                "hitsPerPage": 50,
            },
        )
        response.raise_for_status()
        for hit in response.json()["hits"]:
            if not pattern.search(hit["title"]):
                continue
            discussion_url = f"{ITEM_URL}{hit['objectID']}"
            items[hit["objectID"]] = Item(
                source="hn",
                title=hit["title"],
                # Text posts such as "Ask HN" have no url.
                url=hit.get("url") or discussion_url,
                score=hit["points"],
                published_at=datetime.fromtimestamp(hit["created_at_i"], UTC),
                discussion_url=discussion_url,
            )
    return list(items.values())
