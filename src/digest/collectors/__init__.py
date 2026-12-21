import logging
from collections.abc import Callable
from datetime import datetime

import httpx

from digest.collectors import github, hn, huggingface, reddit, rss
from digest.config import Config
from digest.http import make_client
from digest.models import SOURCE_ORDER, Item, Source

logger = logging.getLogger(__name__)

Fetch = Callable[[httpx.Client, Config, datetime], list[Item]]

# Maps a source to a function, not a module: one module can serve two sources.
COLLECTORS: dict[Source, Fetch] = {
    "github": github.fetch,
    "hn": hn.fetch,
    "hf_models": huggingface.fetch_models,
    "hf_papers": huggingface.fetch_papers,
    "rss": rss.fetch,
    "reddit": reddit.fetch,
}


def run_collectors(config: Config, since: datetime) -> tuple[list[Item], list[str]]:
    """Fetch every enabled source; return all items and the sources that failed.

    Single failed feeds are listed as "RSS (host)".
    """
    items: list[Item] = []
    failed: list[str] = []
    with make_client() as client:
        for source in SOURCE_ORDER:
            fetch = COLLECTORS.get(source)
            if fetch is None or source not in config.enabled_sources:
                continue
            try:
                items.extend(fetch(client, config, since))
            except rss.SomeFeedsFailed as error:
                items.extend(error.items)
                failed.extend(f"RSS ({host})" for host in error.hosts)
            except Exception:
                # Deliberately broad: a source that is down or changed must not stop the run.
                logger.exception("Source %s failed", source)
                failed.append(source)
    return items, failed
