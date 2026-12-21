import argparse
import logging
import sys
from datetime import UTC, datetime, timedelta

from digest.collectors import COLLECTORS, run_collectors
from digest.config import load_config
from digest.models import SOURCE_ORDER, Item

LOOKBACK = timedelta(days=7)
TOP_SHOWN = 5


def print_collected(items: list[Item], sources: list[str], failed: list[str]) -> None:
    for source in sources:
        if source in failed:
            print(f"\n{source}: failed")
            continue
        found = sorted((i for i in items if i.source == source), key=lambda i: -i.score)
        print(f"\n{source}: {len(found)} items")
        for item in found[:TOP_SHOWN]:
            print(f"  {item.score:>6.0f}  {item.title}\n          {item.url}")
    print(f"\nFailed sources: {', '.join(failed) or 'none'}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m digest")
    parser.add_argument("--collect-only", action="store_true", help="fetch and print, then exit")
    args = parser.parse_args()
    if not args.collect_only:
        sys.exit("Sending the digest is not implemented yet. Run with --collect-only.")

    logging.basicConfig(level=logging.WARNING)
    config = load_config()
    items, failed = run_collectors(config, datetime.now(UTC) - LOOKBACK)
    sources = [s for s in SOURCE_ORDER if s in config.enabled_sources and s in COLLECTORS]
    print_collected(items, sources, failed)


if __name__ == "__main__":
    main()
