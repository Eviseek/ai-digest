import argparse
import logging
import os
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from digest.collectors import COLLECTORS, run_collectors
from digest.config import Config, load_config
from digest.models import SOURCE_ORDER, Item, Source
from digest.render import Footer, fallback_markdown, render_markdown, to_html
from digest.schedule import CRONS, PRAGUE, should_send
from digest.select import rank_sources, select_items
from digest.send import build_message, send_email, subject_for
from digest.summarize import DigestPlan, SummarizeError, summarize

# Not __name__, which is "__main__" here and would miss the package's log level.
logger = logging.getLogger("digest")

LOOKBACK = timedelta(days=7)
TOP_SHOWN = 5
# A hanging request must leave time to send the degraded digest before the workflow's 20-minute
# limit: collectors take up to about 11 minutes, both attempts here 6 and sending 1. A healthy
# answer should need a minute or two (an estimate), and none of it arrives before it is complete.
CLAUDE_TIMEOUT_SECONDS = 180
CLAUDE_MAX_RETRIES = 1


def print_collected(items: list[Item], sources: list[Source], failed: list[str]) -> None:
    ranked = rank_sources(items)
    for source in sources:
        if source in failed:
            print(f"\n{source}: failed")
            continue
        found = ranked[source]
        print(f"\n{source}: {len(found)} items")
        for item in found[:TOP_SHOWN]:
            print(f"  {item.score:>6.0f}  {item.title}\n          {item.url}")
    print(f"\nFailed sources: {', '.join(failed) or 'none'}")


def build_digest(config: Config, since: datetime) -> tuple[str, bool]:
    """Return the digest as Markdown, and whether it is degraded because Claude failed."""
    collected, failed = run_collectors(config, since)
    items = select_items(collected, config.quotas)
    counts = Counter[str](item.source for item in items)
    footer = Footer(failed_sources=failed, counts=counts, input_tokens=None, output_tokens=None)
    if not items:
        return render_markdown(DigestPlan(sections=[]), items, footer), False

    try:
        client = anthropic.Anthropic(timeout=CLAUDE_TIMEOUT_SECONDS, max_retries=CLAUDE_MAX_RETRIES)
        plan, usage = summarize(items, client)
    except Exception as error:
        # Deliberately broad: the digest must go out even if Claude's answer is broken in a way the
        # SDK doesn't wrap, such as an HTML page or cut-off JSON with status 200. Rendering stays
        # outside this block so that a bug there is not mistaken for a Claude failure.
        expected = isinstance(error, SummarizeError | anthropic.AnthropicError)
        logger.error(
            "Claude step failed: %s: %s", type(error).__name__, error, exc_info=not expected
        )
        return fallback_markdown(items, footer), True
    footer.input_tokens = usage.input_tokens
    footer.output_tokens = usage.output_tokens
    return render_markdown(plan, items, footer), False


def gmail_settings() -> tuple[str, str]:
    """Return the Gmail address and app password, or exit naming the variables that are missing."""
    names = ("GMAIL_ADDRESS", "GMAIL_APP_PASSWORD")
    # An unset GitHub Actions secret arrives as an empty string.
    values = [os.environ.get(name, "").strip() for name in names]
    if missing := [name for name, value in zip(names, values, strict=True) if not value]:
        sys.exit(f"Set {' and '.join(missing)} in the environment or .env, or run with --dry-run.")
    return values[0], values[1]


def is_due() -> bool:
    """Whether this run should send, or exit if an unknown cron started it."""
    event_name = os.environ.get("EVENT_NAME", "")
    if not event_name:  # a local run
        return True
    schedule = os.environ.get("EVENT_SCHEDULE", "")
    if event_name == "schedule" and schedule not in CRONS:
        # Skipping would stop the digest without anyone noticing; a failed run notifies the owner.
        sys.exit(f"Unknown schedule {schedule!r}: add it to CRONS in src/digest/schedule.py.")
    if should_send(event_name, schedule, datetime.now(UTC)):
        return True
    logger.info("Not sending: event %r, schedule %r is not due now.", event_name, schedule)
    return False


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m digest")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--collect-only", action="store_true", help="fetch and print, then exit")
    mode.add_argument("--dry-run", action="store_true", help="print the digest, don't send it")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    # INFO only for our own code: it includes Claude's token usage. httpx would log every request.
    logger.setLevel(logging.INFO)
    load_dotenv(Path(".env"))
    config = load_config()
    since = datetime.now(UTC) - LOOKBACK

    if args.collect_only:
        items, failed = run_collectors(config, since)
        sources: list[Source] = [
            s for s in SOURCE_ORDER if s in config.enabled_sources and s in COLLECTORS
        ]
        print_collected(items, sources, failed)
        return

    if not args.dry_run and not is_due():
        return

    # Read before collecting, so that a missing secret fails at once and costs nothing.
    gmail = None if args.dry_run else gmail_settings()
    text, degraded = build_digest(config, since)
    subject = subject_for(datetime.now(PRAGUE).date(), degraded)
    if gmail is None:
        print(f"Subject: {subject}\n\n{text}")
        return

    address, app_password = gmail
    send_email(build_message(subject, text, to_html(text), address), address, app_password)
    logger.info("Sent: %s", subject)


if __name__ == "__main__":
    main()
