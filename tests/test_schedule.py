import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from digest.schedule import CRONS, should_send

SUMMER_CRON = "0 8 * * 1"
WINTER_CRON = "0 9 * * 1"
WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "digest.yml"


@pytest.mark.parametrize(
    ("day", "summer_sends"),
    [
        ((2027, 3, 22), False),
        ((2027, 3, 29), True),
        ((2027, 10, 25), True),
        ((2027, 11, 1), False),
    ],
    ids=["before spring switch", "after spring", "before autumn switch", "after autumn"],
)
def test_should_send_dst(day: tuple[int, int, int], summer_sends: bool):
    at_8 = datetime(*day, 8, 5, tzinfo=UTC)
    at_9 = datetime(*day, 9, 5, tzinfo=UTC)

    assert should_send("schedule", SUMMER_CRON, at_8) is summer_sends
    assert should_send("schedule", WINTER_CRON, at_9) is not summer_sends


@pytest.mark.parametrize("schedule", [None, "", SUMMER_CRON, WINTER_CRON])
@pytest.mark.parametrize("month", [1, 7], ids=["winter", "summer"])
def test_should_send_manual(month: int, schedule: str | None):
    assert should_send("workflow_dispatch", schedule, datetime(2027, month, 4, 15, tzinfo=UTC))


def test_should_send_late_start():
    assert should_send("schedule", WINTER_CRON, datetime(2027, 1, 4, 10, 40, tzinfo=UTC))


@pytest.mark.parametrize(
    ("event_name", "schedule"),
    [("push", None), ("push", WINTER_CRON), ("schedule", None), ("schedule", "0 7 * * 1")],
)
def test_should_send_nothing_else(event_name: str, schedule: str | None):
    assert not should_send(event_name, schedule, datetime(2027, 1, 4, 9, 5, tzinfo=UTC))


def test_workflow_crons_match_the_code():
    # Read as text, so that no YAML library is needed.
    crons = re.findall(r"""cron:\s*["']([^"']+)["']""", WORKFLOW.read_text())

    assert sorted(crons) == sorted(CRONS)
