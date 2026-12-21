from datetime import UTC, datetime
from urllib.parse import urljoin

import httpx

from digest.collectors.text import collapse, shorten
from digest.config import Config
from digest.models import Item

BASE_URL = "https://www.reddit.com"


def fetch(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
    """Return the week's top posts since `since` from each subreddit, without stickied ones."""
    items: dict[str, Item] = {}
    for sub in config.reddit_subs:
        response = client.get(
            f"{BASE_URL}/r/{sub}/top.json",
            # raw_json stops Reddit from HTML-escaping "&" and friends in titles and URLs.
            params={"t": "week", "limit": 25, "raw_json": 1},
        )
        response.raise_for_status()
        for child in response.json()["data"]["children"]:
            post = child["data"]
            published = datetime.fromtimestamp(post["created_utc"], UTC)
            if post["stickied"] or published < since:
                continue
            # Crossposts can link with a path only.
            url = urljoin(BASE_URL, post["url"])
            items[url] = Item(
                source="reddit",
                title=collapse(post["title"]),
                url=url,
                description=shorten(post["selftext"]),
                score=post["ups"],
                published_at=published,
                discussion_url=f"{BASE_URL}{post['permalink']}",
            )
    return list(items.values())
