import os
from datetime import UTC, datetime

import httpx

from digest.config import Config
from digest.models import Item

SEARCH_URL = "https://api.github.com/search/repositories"


def fetch(client: httpx.Client, config: Config, since: datetime) -> list[Item]:
    """Return the most starred repositories created since `since`, one search per topic."""
    headers = {}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    created = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    items: dict[str, Item] = {}
    for topic in config.github_topics:
        response = client.get(
            SEARCH_URL,
            params={
                "q": f"created:>={created} topic:{topic}",
                "sort": "stars",
                "order": "desc",
                "per_page": 30,
            },
            headers=headers,
        )
        response.raise_for_status()
        # Indexing, not .get(): a changed response shape must raise, not look like a quiet week.
        for repo in response.json()["items"]:
            items[repo["full_name"]] = Item(
                source="github",
                title=repo["full_name"],
                url=repo["html_url"],
                description=repo["description"] or "",
                score=repo["stargazers_count"],
                published_at=datetime.fromisoformat(repo["created_at"]),
            )
    return list(items.values())
