import logging
from datetime import datetime
from typing import Literal, get_args
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from pydantic import BaseModel

logger = logging.getLogger(__name__)

Source = Literal["github", "hn", "hf_models", "hf_papers", "rss", "reddit"]
SOURCE_ORDER: tuple[Source, ...] = get_args(Source)


class Item(BaseModel):
    id: str = ""
    source: Source
    title: str
    url: str
    description: str = ""
    score: float = 0
    published_at: datetime | None = None
    discussion_url: str | None = None


def _is_tracking(param: str) -> bool:
    name = unquote_plus(param.partition("=")[0])
    return name.startswith("utm_") or name in ("ref", "source")


def normalize_url(url: str) -> str:
    """Return the form of `url` used to tell whether two items are the same page."""
    parts = urlsplit(url)
    userinfo, at, host = parts.netloc.rpartition("@")
    netloc = userinfo + at + host.lower().removeprefix("www.")
    # Filtered as raw text so that kept params are not reordered or re-encoded.
    query = "&".join(p for p in parts.query.split("&") if p and not _is_tracking(p))
    return urlunsplit((parts.scheme.lower(), netloc, parts.path.rstrip("/"), query, ""))


def _dedupe_key(item: Item) -> str | None:
    """Return the normalized URL of `item`, or None if it is empty or can't be parsed."""
    if not item.url:
        return None
    try:
        return normalize_url(item.url)
    except ValueError:
        return None


def dedupe(items: list[Item]) -> list[Item]:
    """Keep one item per normalized URL, preferring the earliest source in SOURCE_ORDER."""
    kept: dict[str, Item] = {}
    for item in items:
        key = _dedupe_key(item)
        if key is None:
            logger.warning("Dropping %s item with unusable URL: %r", item.source, item.title)
            continue
        current = kept.get(key)
        if current is None:
            kept[key] = item
            continue
        winner, loser = current, item
        if SOURCE_ORDER.index(item.source) < SOURCE_ORDER.index(current.source):
            winner, loser = item, current
        if winner.discussion_url is None and loser.discussion_url is not None:
            winner = winner.model_copy(update={"discussion_url": loser.discussion_url})
        kept[key] = winner
    return list(kept.values())
