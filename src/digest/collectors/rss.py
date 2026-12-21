import calendar
import logging
from datetime import UTC, datetime
from urllib.parse import urlsplit

import feedparser
import httpx

from digest.collectors.text import collapse, shorten, strip_html
from digest.config import Config
from digest.models import Item

logger = logging.getLogger(__name__)


class SomeFeedsFailed(Exception):
    """Some feeds failed, but not all; carries the `items` of the others and the failed `hosts`."""

    def __init__(self, items: list[Item], hosts: list[str]) -> None:
        super().__init__(f"feeds failed: {', '.join(hosts)}")
        self.items = items
        self.hosts = hosts


def _host(url: str) -> str:
    """Return the host of `url`, or all of `url` if it is malformed."""
    try:
        return (urlsplit(url).hostname or url).removeprefix("www.")
    except ValueError:
        return url


def _fetch_feed(client: httpx.Client, url: str, since: datetime) -> list[Item]:
    """Return the entries of the feed at `url` dated `since` or later."""
    response = client.get(url, follow_redirects=True)
    response.raise_for_status()
    feed = feedparser.parse(response.content)
    # feedparser does not raise on a broken or non-feed body, it just finds nothing.
    if not feed.entries:
        raise ValueError(f"no entries in feed: {feed.get('bozo_exception', 'empty')}")

    dates = [e.get("published_parsed") or e.get("updated_parsed") for e in feed.entries]
    # Without any date every entry would be skipped, which must not look like a quiet week.
    if not any(dates):
        raise ValueError("no entry in feed has a parseable date")

    items = []
    for entry, parsed in zip(feed.entries, dates, strict=True):
        if parsed is None:
            continue
        # timegm reads the struct as UTC, which feedparser's are; mktime would assume local time.
        published = datetime.fromtimestamp(calendar.timegm(parsed), UTC)
        if published < since:
            continue
        items.append(
            Item(
                source="rss",
                title=collapse(entry.get("title", "")),
                url=entry.get("link", ""),
                description=shorten(strip_html(entry.get("summary", ""))),
                published_at=published,
            )
        )
    return items


def fetch(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
    """Return recent entries of all feeds.

    Raises RuntimeError if every feed fails, or SomeFeedsFailed, which has the entries of the
    others, if only some do.
    """
    items: dict[str, Item] = {}
    failed: list[str] = []
    for url in config.rss_feeds:
        try:
            found = _fetch_feed(client, url, since)
        except Exception as error:
            # Deliberately broad: one feed that is down or changed must not lose the others.
            logger.warning("Feed %s failed: %s", url, error)
            failed.append(url)
            continue
        items.update((item.url, item) for item in found)
    if failed and len(failed) == len(config.rss_feeds):
        raise RuntimeError(f"all {len(failed)} feeds failed")
    if failed:
        # Each host once, in the order of the config.
        raise SomeFeedsFailed(list(items.values()), list(dict.fromkeys(map(_host, failed))))
    return list(items.values())
