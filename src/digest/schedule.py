"""Which scheduled run sends the digest.

It is due on Monday at 10:00 in Prague. GitHub cron is in UTC and ignores daylight saving time, so
the workflow has one cron for each half of the year, and only one of the two runs may send.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PRAGUE = ZoneInfo("Europe/Prague")

# Each cron in .github/workflows/digest.yml, with the UTC offset of Prague at which it sends.
CRONS = {
    "0 8 * * 1": timedelta(hours=2),  # summer time
    "0 9 * * 1": timedelta(hours=1),  # winter time
}


def should_send(event_name: str, schedule: str | None, now: datetime) -> bool:
    """Whether the run started by `event_name` should send the digest.

    `schedule` is the cron that fired, for a scheduled run. Going by it rather than by the time
    of day keeps a run that GitHub started late working.
    """
    if event_name == "workflow_dispatch":
        return True
    if event_name == "schedule" and schedule in CRONS:
        return now.astimezone(PRAGUE).utcoffset() == CRONS[schedule]
    return False
