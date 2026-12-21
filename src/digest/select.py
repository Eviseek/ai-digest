from datetime import UTC, datetime

from digest.models import SOURCE_ORDER, Item, Source

OLDEST = datetime.min.replace(tzinfo=UTC)


def top_per_source(items: list[Item], quotas: dict[Source, int]) -> list[Item]:
    """Return each source's best items up to its quota, with IDs i1, i2, ... in output order."""
    selected: list[Item] = []
    for source in SOURCE_ORDER:
        found = [item for item in items if item.source == source]
        if source == "rss":
            # Feeds have no popularity number.
            found.sort(key=lambda item: item.published_at or OLDEST, reverse=True)
        else:
            found.sort(key=lambda item: item.score, reverse=True)
        selected.extend(found[: quotas.get(source, 0)])
    return [item.model_copy(update={"id": f"i{n}"}) for n, item in enumerate(selected, start=1)]
