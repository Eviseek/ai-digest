import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from digest.models import Source


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    github_topics: list[str]
    hn_keywords: list[str]
    hn_min_points: int
    rss_feeds: list[str]
    reddit_subs: list[str]
    quotas: dict[Source, int]
    enabled_sources: list[Source]


def load_config(path: Path = Path("config.toml")) -> Config:
    with path.open("rb") as file:
        return Config.model_validate(tomllib.load(file))
