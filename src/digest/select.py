from datetime import UTC, datetime

from digest.models import SOURCE_ORDER, Item, Source, dedupe, normalize_url

OLDEST = datetime.min.replace(tzinfo=UTC)


def rank_sources(items: list[Item]) -> dict[Source, list[Item]]:
    """Return each source's items best first, one per page and without unusable URLs."""
    ranked: dict[Source, list[Item]] = {}
    for source in SOURCE_ORDER:
        found = [item for item in items if item.source == source]
        if source == "rss":
            # Feeds have no popularity number.
            found.sort(key=lambda item: item.published_at or OLDEST, reverse=True)
        else:
            found.sort(key=lambda item: item.score, reverse=True)
        # Sorted first, so that the best of several items for one page is the one kept.
        ranked[source] = dedupe(found)
    return ranked


def _add_discussions(selected: list[Item], collected: list[Item]) -> list[Item]:
    """Give items without a discussion the first one that `collected` has for their page."""
    found: dict[str, str] = {}
    for item in collected:
        if item.discussion_url:
            found.setdefault(normalize_url(item.url), item.discussion_url)
    return [
        item.model_copy(
            update={"discussion_url": item.discussion_url or found.get(normalize_url(item.url))}
        )
        for item in selected
    ]


def select_items(items: list[Item], quotas: dict[Source, int]) -> list[Item]:
    """Return each source's best items up to its quota, with IDs i1, i2, ... in output order.

    Sources are merged only after the cut, so a page stays if any of its sources selects it.
    """
    ranked = rank_sources(items)
    selected = [item for source, found in ranked.items() for item in found[: quotas.get(source, 0)]]
    collected = [item for found in ranked.values() for item in found]
    merged = dedupe(_add_discussions(selected, collected))
    return [item.model_copy(update={"id": f"i{n}"}) for n, item in enumerate(merged, start=1)]
