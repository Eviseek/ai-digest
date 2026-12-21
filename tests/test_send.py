import smtplib
import ssl
from datetime import date
from email.message import EmailMessage

import pytest

from digest.models import Item
from digest.render import Footer, render_markdown, to_html
from digest.send import build_message, send_email, subject_for
from digest.summarize import DigestPlan, Entry, Section

ADDRESS = "me@example.com"


@pytest.mark.parametrize(
    ("end", "degraded", "subject"),
    [
        (date(2026, 12, 21), False, "AI this week — Dec 14–Dec 21"),
        (date(2026, 12, 21), True, "[degraded] AI this week — Dec 14–Dec 21"),
        (date(2027, 1, 4), False, "AI this week — Dec 28–Jan 4"),
    ],
)
def test_subject_for(end: date, degraded: bool, subject: str):
    assert subject_for(end, degraded) == subject


def parts(message: EmailMessage) -> tuple[str, str]:
    plain, html = message.iter_parts()
    assert isinstance(plain, EmailMessage)
    assert isinstance(html, EmailMessage)
    return plain.get_content(), html.get_content()


def test_build_message_utf8():
    body = "日本語のモデル 🚀"
    message = build_message("Subject — 🚀", body, f"<p>{body}</p>", ADDRESS)

    assert message["From"] == message["To"] == ADDRESS
    assert message["Subject"] == "Subject — 🚀"
    assert message.get_content_type() == "multipart/alternative"
    types = [part.get_content_type() for part in message.iter_parts()]
    assert types == ["text/plain", "text/html"]
    plain, html = parts(message)
    assert body in plain
    assert body in html


def test_plain_text_shows_titles_as_written():
    title = r"my_model [v2] *new* #1 `x` a&b <tag> &lt; &amp;lt; \_ C:\\tmp"
    item = Item(source="github", title=title, url="https://github.com/a/b?x=1&y=2")
    entry = Entry(headline=title, line="", item_ids=["i1"])
    plan = DigestPlan(sections=[Section(name="Research", entries=[entry])])
    item.id = "i1"
    footer = Footer(failed_sources=[], counts={}, input_tokens=1, output_tokens=2)
    markdown_text = render_markdown(plan, [item], footer)

    message = build_message("s", markdown_text, to_html(markdown_text), ADDRESS)

    plain, _ = parts(message)
    assert f"**{title}**" in plain
    assert "(https://github.com/a/b?x=1&y=2)" in plain


class FakeSMTP:
    calls: list[tuple[object, ...]] = []

    def __init__(self, host: str, port: int, *, timeout: float, context: ssl.SSLContext):
        assert timeout > 0
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        self.calls.append(("connect", host, port))

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *args: object) -> None:
        self.calls.append(("quit",))

    def login(self, user: str, password: str) -> None:
        self.calls.append(("login", user, password))

    def send_message(self, message: EmailMessage) -> None:
        self.calls.append(("send", message))


@pytest.mark.parametrize("password", ["abcdefghijklmnop", "abcd efgh ijkl\xa0mnop"])
def test_send_email(monkeypatch: pytest.MonkeyPatch, password: str):
    monkeypatch.setattr(FakeSMTP, "calls", [])
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    message = EmailMessage()

    send_email(message, ADDRESS, password)

    assert FakeSMTP.calls == [
        ("connect", "smtp.gmail.com", 465),
        ("login", ADDRESS, "abcdefghijklmnop"),
        ("send", message),
        ("quit",),
    ]
