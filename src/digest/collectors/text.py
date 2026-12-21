from html.parser import HTMLParser

# Claude only gets the first 300 characters of a description.
MAX_DESCRIPTION = 300
# Tags that separate words even when the HTML has no whitespace around them.
BLOCK_TAGS = {"blockquote", "br", "div", "h1", "h2", "h3", "h4", "li", "ol", "p", "pre", "ul"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def collapse(text: str) -> str:
    """Return `text` on one line with single spaces."""
    return " ".join(text.split())


def shorten(text: str) -> str:
    """Return `text` as a one-line description of limited length."""
    return collapse(text)[:MAX_DESCRIPTION].rstrip()


def strip_html(html: str) -> str:
    """Return the text of `html` without tags, with entities decoded."""
    extractor = _TextExtractor()
    extractor.feed(html)
    extractor.close()
    return "".join(extractor.parts)
