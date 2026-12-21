from datetime import UTC, datetime, timedelta

import httpx

from digest.collectors.text import collapse, shorten
from digest.config import Config
from digest.models import Item

MODELS_URL = "https://huggingface.co/api/models"
PAPERS_URL = "https://huggingface.co/api/daily_papers"


def fetch_models(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
    """Return the models trending now; `since` is unused because older models can trend."""
    response = client.get(MODELS_URL, params={"sort": "trendingScore", "limit": 30})
    response.raise_for_status()

    items: dict[str, Item] = {}
    for model in response.json():
        items[model["id"]] = Item(
            source="hf_models",
            title=model["id"],
            url=f"https://huggingface.co/{model['id']}",
            description=model.get("pipeline_tag") or "",
            score=model["trendingScore"],
            published_at=datetime.fromisoformat(model["createdAt"]),
        )
    return list(items.values())


def fetch_papers(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
    """Return the papers that appeared on Daily Papers since `since`."""
    day = since.astimezone(UTC).date()
    today = datetime.now(UTC).date()

    items: dict[str, Item] = {}
    # One request per day: a single page holds at most 100 papers, about two days' worth.
    while day <= today:
        response = client.get(PAPERS_URL, params={"date": day.isoformat(), "limit": 100})
        response.raise_for_status()
        for entry in response.json():
            paper = entry["paper"]
            # When it appeared on Daily Papers; "publishedAt" is the arXiv date, often older.
            appeared = datetime.fromisoformat(paper["submittedOnDailyAt"])
            if appeared < since:
                continue
            items[paper["id"]] = Item(
                source="hf_papers",
                title=collapse(paper["title"]),
                url=f"https://huggingface.co/papers/{paper['id']}",
                description=shorten(paper["summary"]),
                score=paper["upvotes"],
                published_at=appeared,
            )
        day += timedelta(days=1)
    return list(items.values())
