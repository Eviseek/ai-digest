import logging
import re
import textwrap
from collections import Counter
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import markdown

from digest.models import SOURCE_ORDER, Item
from digest.summarize import MAX_ENTRIES, SECTION_ORDER, DigestPlan, Entry, SectionName

logger = logging.getLogger(__name__)

FALLBACK_PER_SOURCE = 5
MAX_PAGE_NAME = 40
DISCUSSION = "discussion"

SOURCE_NAMES: dict[str, str] = {
    "github": "GitHub",
    "hn": "Hacker News",
    "hf_models": "Hugging Face models",
    "hf_papers": "Hugging Face papers",
    "rss": "RSS",
    "reddit": "Reddit",
}
# Friendly link labels by domain, subdomains included; any other site is shown by its host.
SITE_NAMES = {
    "github.com": "GitHub",
    "huggingface.co": "Hugging Face",
    "news.ycombinator.com": "Hacker News",
    "reddit.com": "Reddit",
}

# Enough for the core syntax `to_html` uses. "|" and "~" only mean something to extensions, and
# "!" only in front of "[". Characters special at the start of a line can't get there, because
# all text is collapsed to one line and follows other markup.
MARKDOWN_SPECIAL = re.compile(r"[\\`*_\[\]#]")
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")
# What makes mail clients turn plain text into a link.
URL_PREFIX = re.compile(r"https?://|www\.", re.IGNORECASE)
HTML_ENTITIES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;"})


@dataclass
class Footer:
    failed_sources: list[str]
    counts: dict[str, int]  # items sent to Claude, per source
    input_tokens: int | None
    output_tokens: int | None


def _one_line(text: str) -> str:
    # Joining first keeps words apart; what is left of the control characters is invisible, and
    # Python-Markdown uses some of them for its own placeholders.
    return CONTROL_CHARS.sub("", " ".join(text.split()))


def _escape(text: str) -> str:
    """Return untrusted `text` as one line that Markdown shows literally."""
    return MARKDOWN_SPECIAL.sub(r"\\\g<0>", _one_line(text)).translate(HTML_ENTITIES)


def _without_url_prefixes(text: str) -> str:
    """Return `text` on one line, with its URLs shortened so that they don't become links."""
    text = _one_line(text)
    # Repeated, because a removal can join the text around it into a new prefix.
    while (shorter := URL_PREFIX.sub("", text)) != text:
        text = shorter
    return text


def _is_blank(text: str) -> bool:
    """Whether `text` shows nothing, as with only spaces, control or zero-width characters."""
    return not any(char.isprintable() and not char.isspace() for char in text)


def _safe_url(url: str | None) -> str | None:
    """Return `url` encoded so that it is safe in a Markdown link, or None if it can't be one."""
    try:
        parts = urlsplit(url or "")
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host:
        return None
    if re.search(r"[^\w.:@%\[\]-]", parts.netloc):
        return None
    # Everything not listed is percent-encoded; "%" is listed to keep existing encoding.
    safe = "%/:=?~+!$,;@*"
    result = f"{parts.scheme}://{parts.netloc}{quote(parts.path, safe=safe)}"
    # No "&" may end up right before the "#": "&#60" would be read as an HTML entity.
    if query := parts.query.rstrip("&"):
        result += f"?{quote(query, safe=safe + '&')}"
    if parts.fragment:
        result += f"#{quote(parts.fragment, safe=safe + '&')}"
    # The same goes for named entities such as "&lt;".
    return re.sub(r"(&\w+);", r"\1%3B", result)


def _link_label(url: str) -> str:
    """Name the site that `url` opens, whichever source it came from."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    for domain, name in SITE_NAMES.items():
        # The dot keeps out lookalikes such as notgithub.com.
        if host == domain or host.endswith(f".{domain}"):
            return name
    return host


def _links(item: Item) -> list[tuple[str, str]]:
    """Return the usable links of `item` as (label, URL), each URL once."""
    links: list[tuple[str, str]] = []
    url = _safe_url(item.url)
    if url:
        links.append((_link_label(url), url))
    discussion_url = _safe_url(item.discussion_url)
    if discussion_url and discussion_url != url:
        links.append((DISCUSSION, discussion_url))
    return links


def _stars(item: Item) -> str:
    return f" ⭐ {item.score:.0f}" if item.source == "github" else ""


def _page_name(item: Item, *, full: bool = False) -> str:
    """Return a short name for the page of `item`, or "" if its title shows nothing.

    Repositories and models go by their name without the owner, unless `full`.
    """
    title = _without_url_prefixes(item.title)
    if _is_blank(title):
        return ""
    if item.source in ("github", "hf_models"):
        return title if full else title.rpartition("/")[2]
    short = textwrap.shorten(title, MAX_PAGE_NAME, placeholder="…")
    # Nothing is left if the first word is too long, as in languages written without spaces.
    return short if short != "…" else title[: MAX_PAGE_NAME - 1] + "…"


def _render_entry(entry: Entry, items: list[Item]) -> str | None:
    """Return `entry` as a list item linking to all `items`, or None if they have no link."""
    shown: set[str] = set()
    linked: list[tuple[Item, list[tuple[str, str]]]] = []
    for item in items:
        new = [(label, url) for label, url in _links(item) if url not in shown]
        if new:
            shown.update(url for _, url in new)
            linked.append((item, new))
    if not linked:
        return None

    # Several links to one site would all read the same, so those are named after their page.
    labels = Counter(label for _, new in linked for label, _ in new)
    names = Counter(_page_name(item) for item, _ in linked)
    links: list[str] = []
    for item, new in linked:
        parts: list[str] = []
        for label, url in new:
            if label != DISCUSSION and labels[label] > 1:
                label = _page_name(item, full=names[_page_name(item)] > 1) or label
            # The stars belong to the repository, not to its discussion.
            stars = "" if label == DISCUSSION else _stars(item)
            parts.append(f"[{_escape(label)}]({url}){stars}")
        links.append(" · ".join(parts))

    texts = map(_without_url_prefixes, (entry.headline, items[0].title, "Untitled"))
    headline = _escape(next(text for text in texts if not _is_blank(text)))
    line = _without_url_prefixes(entry.line)
    line = "" if _is_blank(line) else _escape(line)
    if line and not line.endswith((".", "!", "?", "…")):
        line += "."
    text = f"**{headline}** — {line}" if line else f"**{headline}**"
    return f"- {text} {' · '.join(links)}"


def _render_footer(footer: Footer) -> str:
    counts = [f"{SOURCE_NAMES.get(s, _escape(s))} {n}" for s, n in footer.counts.items()]
    failed = [SOURCE_NAMES.get(s, _escape(s)) for s in footer.failed_sources]
    if footer.input_tokens is None or footer.output_tokens is None:
        tokens = "not available"
    else:
        tokens = f"{footer.input_tokens} in, {footer.output_tokens} out"
    # Two trailing spaces are a Markdown line break.
    return (
        "---\n\n"
        f"Failed sources: {', '.join(failed) or 'none'}  \n"
        f"Items considered: {', '.join(counts) or 'none'}  \n"
        f"Claude tokens: {tokens}\n"
    )


def _collect_entries(plan: DigestPlan, items: list[Item]) -> dict[SectionName, list[str]]:
    """Return the rendered entries per section, in display order and at most MAX_ENTRIES."""
    by_id = {item.id: item for item in items}
    used: set[str] = set()
    rendered: dict[SectionName, list[str]] = {name: [] for name in SECTION_ORDER}
    count = cut = 0
    for name in SECTION_ORDER:
        # Claude may return a section twice.
        for entry in (e for s in plan.sections if s.name == name for e in s.entries):
            found: list[Item] = []
            for item_id in entry.item_ids:
                if item_id not in by_id:
                    logger.warning("Dropping unknown item ID %r", item_id)
                elif item_id in used:
                    logger.warning("Dropping repeated item ID %r", item_id)
                else:
                    used.add(item_id)
                    found.append(by_id[item_id])
            text = _render_entry(entry, found) if found else None
            if text is None:
                logger.warning("Dropping entry without usable items: %r", entry.headline)
            elif count == MAX_ENTRIES:
                cut += 1
            else:
                rendered[name].append(text)
                count += 1
    if cut:
        logger.warning("Cut %d entries over the limit of %d", cut, MAX_ENTRIES)
    return rendered


def render_markdown(plan: DigestPlan, items: list[Item], footer: Footer) -> str:
    """Render the digest; every link comes from `items`, looked up by the IDs in `plan`."""
    blocks = [
        f"## {name}\n\n" + "\n".join(entries)
        for name, entries in _collect_entries(plan, items).items()
        if entries
    ]
    if not blocks:
        blocks = ["Quiet week: nothing stood out."]
    return "\n\n".join([*blocks, _render_footer(footer)])


def fallback_markdown(items: list[Item], footer: Footer) -> str:
    """Render the first items of each source without summaries, for when the Claude step fails.

    Expects `items` as `select_items` returns them, best first.
    """
    blocks = [
        "**Degraded digest:** the Claude step failed this week, so these are the top items of "
        "each source, without summaries."
    ]
    for source in SOURCE_ORDER:
        lines: list[str] = []
        for item in [i for i in items if i.source == source][:FALLBACK_PER_SOURCE]:
            links = _links(item)
            if not links:
                logger.warning("Dropping item without a usable link: %r", item.title)
                continue
            # The title is the text of the first link; an empty one would leave nothing to click.
            links[0] = (links[0][0] if _is_blank(item.title) else item.title, links[0][1])
            text = " · ".join(f"[{_escape(label)}]({url})" for label, url in links)
            lines.append(f"- {text}{_stars(item)}")
        if lines:
            blocks.append(f"## {SOURCE_NAMES[source]}\n\n" + "\n".join(lines))
    return "\n\n".join([*blocks, _render_footer(footer)])


def to_html(markdown_text: str) -> str:
    return markdown.markdown(markdown_text)
