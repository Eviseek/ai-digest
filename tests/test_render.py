import logging
from html.parser import HTMLParser

import pytest

from digest.models import Item
from digest.render import Footer, fallback_markdown, render_markdown, to_html
from digest.summarize import DigestPlan, Entry, Section, SectionName

FOOTER = Footer(failed_sources=["reddit"], counts={"github": 2}, input_tokens=100, output_tokens=20)


def item(id: str, url: str | None = None, **fields: str) -> Item:
    values = {"title": f"title {id}", "url": url or f"https://github.com/a/{id}", **fields}
    return Item.model_validate({"id": id, "source": "github", **values})


def section(name: SectionName, *entries: Entry) -> Section:
    return Section(name=name, entries=list(entries))


def entry(*item_ids: str, headline: str = "Headline", line: str = "One line") -> Entry:
    return Entry(headline=headline, line=line, item_ids=list(item_ids))


def hrefs(html: str) -> list[str | None]:
    """Return the decoded href of every link in `html`."""
    found: list[str | None] = []

    class Links(HTMLParser):
        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            if tag == "a":
                found.append(dict(attrs)["href"])

    Links().feed(html)
    return found


def test_render_drops_unknown_and_duplicate_ids():
    plan = DigestPlan(
        sections=[
            section(
                "New models",
                entry("i1", "i99", headline="First"),
                entry("i1", headline="Repeated"),
                entry("i99", headline="Unknown"),
            )
        ]
    )

    result = render_markdown(plan, [item("i1")], FOOTER)

    assert "First" in result
    assert "i99" not in result
    assert result.count("https://github.com/a/i1") == 1
    assert "Repeated" not in result
    assert "Unknown" not in result


def test_render_escapes_titles():
    plan = DigestPlan(
        sections=[
            section(
                "New models",
                entry("i1", headline="`[x](https://evil)` <script>"),
                entry("i2", headline="日本語のモデル"),
            )
        ]
    )

    html = to_html(render_markdown(plan, [item("i1"), item("i2")], FOOTER))

    assert "<script" not in html
    assert hrefs(html) == ["https://github.com/a/i1", "https://github.com/a/i2"]
    assert "日本語のモデル" in html


def test_render_quiet_week():
    result = render_markdown(DigestPlan(sections=[]), [], FOOTER)

    assert "Quiet week" in result
    assert "Failed sources: Reddit" in result
    assert "GitHub 2" in result


def test_footer_names_failed_sources():
    footer = Footer(["rss", "RSS (openai.com)"], counts={}, input_tokens=None, output_tokens=None)

    result = render_markdown(DigestPlan(sections=[]), [], footer)

    assert "Failed sources: RSS, RSS (openai.com)  \n" in result


def test_render_section_order():
    plan = DigestPlan(
        sections=[
            section("Research", entry("i1")),
            section("Worth learning"),
            section("Tools & skills going viral", entry("i2")),
            section("New models", entry("i3")),
        ]
    )

    result = render_markdown(plan, [item("i1"), item("i2"), item("i3")], FOOTER)

    headings = [line for line in result.splitlines() if line.startswith("## ")]
    assert headings == ["## New models", "## Tools & skills going viral", "## Research"]


def test_render_caps_entries(caplog: pytest.LogCaptureFixture):
    items = [item(f"i{n}") for n in range(30)]
    plan = DigestPlan(sections=[section("New models", *(entry(i.id) for i in items))])

    with caplog.at_level(logging.WARNING):
        result = render_markdown(plan, items, FOOTER)

    assert result.count("**Headline**") == 25
    assert "25" in caplog.text


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://en.wikipedia.org/wiki/A_(b)", "https://en.wikipedia.org/wiki/A_%28b%29"),
        ("https://a.com/x y\"<z>'", "https://a.com/x%20y%22%3Cz%3E%27"),
        ("https://a.com/`b`\\*c*_d_[e]", "https://a.com/%60b%60%5C*c*_d_%5Be%5D"),
        ("https://a.com/?a=1&copy=2&lt;=3", "https://a.com/?a=1&copy=2&lt%3B=3"),
        ("https://a.com/a%20b#c", "https://a.com/a%20b#c"),
        ("https://a.com/?a=1&#60;", "https://a.com/?a=1#60;"),
    ],
)
def test_urls_survive_markdown(url: str, expected: str):
    items = [item("i1", url=url, discussion_url=url)]
    plan = DigestPlan(sections=[section("New models", entry("i1"))])

    # The discussion is the same page, so there is one link.
    assert hrefs(to_html(render_markdown(plan, items, FOOTER))) == [expected]
    assert hrefs(to_html(fallback_markdown(items, FOOTER))) == [expected]


def test_only_http_urls_become_links():
    items = [
        item(
            "i1", url="javascript:alert(1)", discussion_url="https://news.ycombinator.com/item?id=1"
        ),
        item("i2", discussion_url="data:text/html,x"),
    ]
    plan = DigestPlan(sections=[section("New models", entry("i1", "i2"))])
    expected = ["https://news.ycombinator.com/item?id=1", "https://github.com/a/i2"]

    assert hrefs(to_html(render_markdown(plan, items, FOOTER))) == expected
    assert hrefs(to_html(fallback_markdown(items, FOOTER))) == expected


def test_fallback_empty_title_has_link_text():
    result = fallback_markdown([item("i1", title=" \n\x02\u200b ")], FOOTER)

    assert "[GitHub](https://github.com/a/i1)" in result


@pytest.mark.parametrize(
    ("source", "url", "label"),
    [
        ("hn", "https://github.com/a/b", "GitHub"),
        ("rss", "https://huggingface.co/blog/x", "Hugging Face"),
        ("rss", "https://news.ycombinator.com/item?id=1", "Hacker News"),
        ("hn", "https://www.reddit.com/r/x", "Reddit"),
        ("hn", "https://gist.github.com/a/1", "GitHub"),
        ("github", "https://github.com.evil.com/a", "github.com.evil.com"),
        ("github", "https://notgithub.com/a", "notgithub.com"),
        ("github", "https://user.github.io/a", "user.github.io"),
        ("rss", "https://www.example.com/a", "example.com"),
    ],
)
def test_link_label_names_destination(source: str, url: str, label: str):
    items = [Item.model_validate({"id": "i1", "source": source, "title": "t", "url": url})]
    plan = DigestPlan(sections=[section("New models", entry("i1"))])

    assert f"[{label}]({url})" in render_markdown(plan, items, FOOTER)


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("See https://evil.com now", "See evil.com now"),
        ("See HTTP://WWW.evil.com now", "See evil.com now"),
        ("See www.evil.com now", "See evil.com now"),
        ("See hthttps://tps://evil.com now", "See evil.com now"),
        ("See wwhttp://w.evil.com now", "See evil.com now"),
        ("See ht\x00tps://evil.com now", "See evil.com now"),
        ("https:// Fast", "Fast"),
        ("Node.js and claude.ai over HTTPS", "Node.js and claude.ai over HTTPS"),
    ],
)
def test_claude_text_has_no_url_prefix(text: str, shown: str):
    plan = DigestPlan(sections=[section("New models", entry("i1", headline=text, line=text))])

    result = render_markdown(plan, [item("i1")], FOOTER)

    assert f"- **{shown}** — {shown}. [GitHub]" in result
    assert f"<strong>{shown}</strong> — {shown}. <a " in to_html(result)


@pytest.mark.parametrize(
    ("title", "headline"),
    [("https://a.com is down", "a.com is down"), ("www.", "Untitled")],
)
def test_headline_of_only_a_prefix_falls_back(title: str, headline: str):
    plan = DigestPlan(
        sections=[section("New models", entry("i1", headline="https://", line="http://\u200b"))]
    )

    result = render_markdown(plan, [item("i1", title=title)], FOOTER)

    # The line is blank too, so it is left out.
    assert f"- **{headline}** [GitHub]" in result
    assert f"<strong>{headline}</strong> <a " in to_html(result)


def test_fallback_keeps_url_prefix_in_link_text():
    result = fallback_markdown([item("i1", title="https://a.com is down")], FOOTER)

    assert "[https://a.com is down](https://github.com/a/i1)" in result
