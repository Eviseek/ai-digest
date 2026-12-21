from digest.models import Item
from digest.select import top_per_source


def test_top_per_source_quota_and_ids():
    items = [
        Item(source="github", title=f"repo {n}", url=f"https://github.com/a/{n}", score=n)
        for n in range(20)
    ]

    result = top_per_source(items, {"github": 15})

    assert [item.score for item in result] == list(range(19, 4, -1))
    assert [item.id for item in result] == [f"i{n}" for n in range(1, 16)]
